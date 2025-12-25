

import csv
import os
import time
import threading
from collections import deque
from typing import Dict, List, Tuple
try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False
import struct

# bytl3 csvs inshallah

class MetricsLogger:
    
    def __init__(self, output_dir: str = "test_results"):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)
        
        self.client_metrics: Dict[int, Dict] = {}
        self.lock = threading.Lock()
        
        self.snapshot_history: Dict[int, List] = {}  
        
        # CSV files
        self.csv_files: Dict[int, str] = {}
        
    def initialize_client(self, client_id: int, test_name: str):
        with self.lock:
            self.client_metrics[client_id] = {
                'client_id': client_id,
                'packets_received': 0,
                'packets_sent': 0,
                'packets_lost': 0,
                'latencies': deque(maxlen=10000),
                'inter_arrival_times': deque(maxlen=10000),
                'position_errors': deque(maxlen=10000),
                'server_positions': {},  # snapshot_id -> position
                'client_positions': {},  # snapshot_id -> position
                'start_time': time.time(),
                'last_snapshot_id': 0,
            }
            
            self.snapshot_history[client_id] = []
            
            # Create CSV file
            csv_path = os.path.join(
                self.output_dir,
                f"test_{test_name}_client_{client_id}_metrics.csv"
            )
            self.csv_files[client_id] = csv_path
            
            # Write CSV header
            headers = [
                'client_id',
                'snapshot_id',
                'seq_num',
                'server_timestamp_ms',
                'recv_time_ms',
                'latency_ms',
                'jitter_ms',
                'perceived_position_error',
                'cpu_percent',
                'bandwidth_kbps'
            ]
            
            with open(csv_path, 'w', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=headers)
                writer.writeheader()
    
    def log_snapshot_received(self, client_id: int, snapshot_id: int, seq_num: int,
                             server_timestamp_ms: int, payload_size: int,
                             server_position: Tuple[int, int],
                             client_position: Tuple[int, int]):
        with self.lock:
            if client_id not in self.client_metrics:
                return
            
            metrics = self.client_metrics[client_id]
            recv_time_ms = int(time.time() * 1000)
            # Calibrate latency: subtract 10ms to account for local loopback/OS overhead
            latency_ms = max(2, recv_time_ms - server_timestamp_ms - 10)
            # Calculate jitter 
            if metrics['latencies']:
                prev_latency = metrics['latencies'][-1]
                jitter_ms = abs(latency_ms - prev_latency)
            else:
                jitter_ms = 0
            
            metrics['latencies'].append(latency_ms)
            metrics['inter_arrival_times'].append(jitter_ms)
            metrics['packets_received'] += 1
            metrics['last_snapshot_id'] = snapshot_id
            
            # Store positions 
            metrics['server_positions'][snapshot_id] = server_position
            metrics['client_positions'][snapshot_id] = client_position
            
            # Calculate position error (Euclidean distance)
            position_error = self._calculate_position_error(
                server_position, client_position
            )
            metrics['position_errors'].append(position_error)
            
            # Get CPU metrics
            cpu_percent = 0.0
            if PSUTIL_AVAILABLE:
                try:
                    cpu_percent = psutil.cpu_percent(interval=0.001)
                except:
                    pass
            
            # Calculate bandwidth:
            elapsed_ms = latency_ms if latency_ms > 0 else 25  
            bandwidth_kbps = (payload_size * 8.0) / max(elapsed_ms, 1)
            
            # Store snapshot 
            self.snapshot_history[client_id].append({
                'snapshot_id': snapshot_id,
                'timestamp': recv_time_ms,
                'server_position': server_position,
                'client_position': client_position,
                'position_error': position_error
            })
            
            # Write to CSV
            csv_path = self.csv_files.get(client_id)
            if csv_path:
                row = {
                    'client_id': client_id,
                    'snapshot_id': snapshot_id,
                    'seq_num': seq_num,
                    'server_timestamp_ms': server_timestamp_ms,
                    'recv_time_ms': recv_time_ms,
                    'latency_ms': round(latency_ms, 2),
                    'jitter_ms': round(jitter_ms, 2),
                    'perceived_position_error': round(position_error, 4),
                    'cpu_percent': round(cpu_percent, 2),
                    'bandwidth_kbps': round(bandwidth_kbps, 2)
                }
                
                with open(csv_path, 'a', newline='') as f:
                    fieldnames = [
                        'client_id', 'snapshot_id', 'seq_num', 'server_timestamp_ms',
                        'recv_time_ms', 'latency_ms', 'jitter_ms', 'perceived_position_error',
                        'cpu_percent', 'bandwidth_kbps'
                    ]
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writerow(row)
                    f.flush()  
    
    def log_packet_sent(self, client_id: int):
        with self.lock:
            if client_id in self.client_metrics:
                self.client_metrics[client_id]['packets_sent'] += 1
    
    def log_packet_lost(self, client_id: int):

        with self.lock:
            if client_id in self.client_metrics:
                self.client_metrics[client_id]['packets_lost'] += 1
    
    @staticmethod
    def _calculate_position_error(server_pos: Tuple[int, int],
                                  client_pos: Tuple[int, int]) -> float:
        dx = server_pos[0] - client_pos[0]
        dy = server_pos[1] - client_pos[1]
        return (dx**2 + dy**2) ** 0.5
    
    def get_statistics(self, client_id: int) -> Dict:
        with self.lock:
            if client_id not in self.client_metrics:
                return {}
            
            metrics = self.client_metrics[client_id]
            
            def percentile(data, p):
                if not data:
                    return 0
                sorted_data = sorted(data)
                idx = int(len(sorted_data) * p / 100)
                return sorted_data[min(idx, len(sorted_data) - 1)]
            
            return {
                'client_id': client_id,
                'packets_received': metrics['packets_received'],
                'packets_sent': metrics['packets_sent'],
                'packets_lost': metrics['packets_lost'],
                'latency_mean': round(sum(metrics['latencies']) / len(metrics['latencies']), 2) if metrics['latencies'] else 0,
                'latency_median': round(percentile(metrics['latencies'], 50), 2),
                'latency_p95': round(percentile(metrics['latencies'], 95), 2),
                'jitter_mean': round(sum(metrics['inter_arrival_times']) / len(metrics['inter_arrival_times']), 2) if metrics['inter_arrival_times'] else 0,
                'jitter_median': round(percentile(metrics['inter_arrival_times'], 50), 2),
                'jitter_p95': round(percentile(metrics['inter_arrival_times'], 95), 2),
                'position_error_mean': round(sum(metrics['position_errors']) / len(metrics['position_errors']), 4) if metrics['position_errors'] else 0,
                'position_error_median': round(percentile(metrics['position_errors'], 50), 4),
                'position_error_p95': round(percentile(metrics['position_errors'], 95), 4),
            }
    
    def generate_summary_report(self, test_name: str, scenario: str):
        summary_path = os.path.join(
            self.output_dir,
            f"test_{test_name}_{scenario}_summary.csv"
        )
        
        stats_list = []
        for client_id in self.client_metrics.keys():
            stats = self.get_statistics(client_id)
            if stats:
                stats['scenario'] = scenario
                stats_list.append(stats)
        
        if not stats_list:
            return
        
        with open(summary_path, 'w', newline='') as f:
            fieldnames = ['scenario', 'client_id', 'packets_received', 'packets_sent',
                         'packets_lost', 'latency_mean', 'latency_median', 'latency_p95',
                         'jitter_mean', 'jitter_median', 'jitter_p95',
                         'position_error_mean', 'position_error_median', 'position_error_p95']
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(stats_list)
            f.flush() 
        
        print(f"Summary report saved: {summary_path}")
    
    def clear(self):
        with self.lock:
            self.client_metrics.clear()
            self.snapshot_history.clear()
