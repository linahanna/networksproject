#!/bin/bash



set -e

# Configuration
NETWORK_INTERFACE="lo"  
TEST_RESULTS_DIR="test_results"
NUM_CLIENTS=4
TEST_DURATION=30  
ITERATIONS=20
SERVER_PORT=9000


mkdir -p "$TEST_RESULTS_DIR"


setup_netem() {
    local impairment_type=$1
    local impairment_value=$2
    local scenario_name=$3
    
    sudo tc qdisc del dev "$NETWORK_INTERFACE" root 2>/dev/null || true
    
    case "$impairment_type" in
        "loss")
            echo -e "Configuring netem with ${impairment_value}% packet loss on ${NETWORK_INTERFACE}..."
            if [ "$impairment_value" -gt 0 ]; then
                sudo tc qdisc add dev "$NETWORK_INTERFACE" root netem loss "$impairment_value"% 2>&1 || {
                    echo -e "Failed to setup netem. Ensure sudo access and correct interface."
                    echo "Trying alternate setup method..."
                    sudo ip link set dev "$NETWORK_INTERFACE" up
                    sudo tc qdisc del dev "$NETWORK_INTERFACE" root 2>/dev/null || true
                    sudo tc qdisc add dev "$NETWORK_INTERFACE" root netem loss "${impairment_value}%"
                }
            else
                echo -e "Baseline test - no network impairment"
            fi
            ;;
        "delay")
            echo -e "Configuring netem with ${impairment_value}ms delay on ${NETWORK_INTERFACE}..."
            sudo tc qdisc add dev "$NETWORK_INTERFACE" root netem delay "$impairment_value"ms 2>&1 || {
                echo -e "Failed to setup netem delay. Ensure sudo access and correct interface."
                echo "Trying alternate setup method..."
                sudo ip link set dev "$NETWORK_INTERFACE" up
                sudo tc qdisc del dev "$NETWORK_INTERFACE" root 2>/dev/null || true
                sudo tc qdisc add dev "$NETWORK_INTERFACE" root netem delay "${impairment_value}ms"
            }
            ;;
        *)
            echo -e "Unknown impairment type: $impairment_type"
            return 1
            ;;
    esac
    
    echo -e "Network configuration complete"
}

# cleanup network emulation
cleanup_netem() {
    sudo tc qdisc del dev "$NETWORK_INTERFACE" root 2>/dev/null || true
}

# start server
start_server() {
    local scenario=$1
    local scenario_dir=$2
    echo -e "Starting server..."
    
    # Kill any existing server on the port
    pkill -f "python.*server.py" 2>/dev/null || true
    sleep 1
    
    python3 server.py > "$scenario_dir/server.log" 2>&1 &
    SERVER_PID=$!
    
    sleep 2
    
    if ! kill -0 $SERVER_PID 2>/dev/null; then
        echo -e "Server failed to start"
        return 1
    fi
    
    echo -e "Server started with PID $SERVER_PID"
    return 0
}

# Function to stop server
stop_server() {
    if [ ! -z "$SERVER_PID" ] && kill -0 $SERVER_PID 2>/dev/null; then
        echo -e "Stopping server (PID: $SERVER_PID)..."
        kill $SERVER_PID 2>/dev/null || true
        sleep 1
    fi
}

run_test_iteration() {
    local iteration=$1
    local impairment_value=$2
    local test_name=$3
    local scenario_dir=$4
    
    echo -e "Iteration ${iteration}/${ITERATIONS} - ${test_name}"
    
    # Start clients in parallel
    local client_pids=()
    
    for client_id in $(seq 0 $((NUM_CLIENTS - 1))); do
        echo -e "CLIENT $client_id Starting..."
        python3 test_client.py "$client_id" "${test_name}_iter${iteration}" "$TEST_DURATION" "$scenario_dir" \
            > "$scenario_dir/client_${client_id}_iter${iteration}.log" 2>&1 &
        client_pids+=($!)
    done
    
    # Wait for all clients to complete
    echo -e "Waiting for all clients to complete..."
    for pid in "${client_pids[@]}"; do
        wait $pid || {
            echo -e "Client process $pid failed"
        }
    done
    
    echo -e "Iteration ${iteration} complete"
}


run_test_scenario() {
    local impairment_type=$1
    local impairment_value=$2
    local scenario_name=$3
    
    echo -e "test Scenario: $scenario_name"

    setup_netem "$impairment_type" "$impairment_value" "$scenario_name"
    
    
    local scenario_dir="$TEST_RESULTS_DIR/$scenario_name"
    mkdir -p "$scenario_dir"
    
    if ! start_server "$scenario_name" "$scenario_dir"; then
        echo -e "failed to start server"
        cleanup_netem
        return 1
    fi
    
    # run iterations
    for iteration in $(seq 1 $ITERATIONS); do
        run_test_iteration "$iteration" "$impairment_value" "$scenario_name" "$scenario_dir"
        
        # brief pause between iterations
        sleep 1
    done
    
    # stop server
    stop_server
    
    # cleanup network
    cleanup_netem
    
    echo -e "$scenario_name testing complete\n"
}

# function to aggregate results
aggregate_results() {
    echo -e "Aggregating Results"

    
    python3 << 'EOF'
import os
import csv
import statistics
from collections import defaultdict

results_dir = "test_results"
aggregated = defaultdict(lambda: defaultdict(list))

# Collect all CSV files from scenario subdirectories
for scenario_dir in os.listdir(results_dir):
    scenario_path = os.path.join(results_dir, scenario_dir)
    if not os.path.isdir(scenario_path):
        continue
    
    for filename in os.listdir(scenario_path):
        if filename.endswith("_metrics.csv"):
            filepath = os.path.join(scenario_path, filename)
            
            # Extract client info from filename
            # Format: test_{test_name}_client_{id}_metrics.csv
            parts = filename.split('_')
            try:
                client_id = parts[-2]
                
                # Read metrics
                with open(filepath, 'r') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        try:
                            aggregated[scenario_dir][client_id].append({
                                'latency': float(row.get('latency_ms', 0)),
                                'jitter': float(row.get('jitter_ms', 0)),
                                'error': float(row.get('perceived_position_error', 0))
                            })
                        except ValueError:
                            continue
            except:
                pass

# Generate aggregated report
report_path = os.path.join(results_dir, "aggregated_results.csv")
with open(report_path, 'w', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=[
        'scenario', 'metric', 'mean', 'median', 'p95'
    ])
    writer.writeheader()
    
    for scenario in sorted(aggregated.keys()):
        for metric_name in ['latency', 'jitter', 'error']:
            all_values = []
            for client_id in aggregated[scenario]:
                for entry in aggregated[scenario][client_id]:
                    all_values.append(entry[metric_name])
            
            if all_values:
                sorted_vals = sorted(all_values)
                p95_idx = int(len(sorted_vals) * 0.95)
                
                writer.writerow({
                    'scenario': scenario,
                    'metric': metric_name,
                    'mean': round(statistics.mean(all_values), 4),
                    'median': round(statistics.median(all_values), 4),
                    'p95': round(sorted_vals[min(p95_idx, len(sorted_vals)-1)], 4)
                })

print(f"Aggregated results written to {report_path}")
EOF
}

main() {
    echo -e "ALO el test shaghal?"
    echo -e "Clients: $NUM_CLIENTS"
    echo -e "Iterations per scenario: $ITERATIONS"
    echo -e "Test duration: $TEST_DURATION seconds"

    
    # Verify Python and dependencies
    if ! command -v python3 &> /dev/null; then
        echo -e "python3 not found"
        exit 1
    fi
    
    if ! command -v sudo &> /dev/null; then
        echo -e "sudo not found"
        exit 1
    fi
    
    if ! command -v tc &> /dev/null; then
        echo -e "tc (traffic control) not found. Install with: sudo apt install iproute2"
        exit 1
    fi
    
    # Run test scenarios
    echo -e "Note: This script requires sudo for network emulation\n"
    
    run_test_scenario "loss" 0 "baseline"
    run_test_scenario "loss" 2 "loss_2pct"
    run_test_scenario "loss" 5 "loss_5pct"
    run_test_scenario "delay" 100 "delay_100ms"
    
    # Aggregate and generate reports
    aggregate_results
    
    echo -e "All tests completed successfully! Mabrooook"
    echo -e "Results saved to: $TEST_RESULTS_DIR"
}

# cleanup on exit
trap cleanup_netem EXIT

# Run main
main "$@"
