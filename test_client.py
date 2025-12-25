import socket
import random
import struct
import time
import threading
import sys
from metrics_logger import MetricsLogger
from pcap_logger import get_pcap_logger

# Configuration
SERVER_ADDR = ('127.0.0.1', 9000)
CLIENT_TIMEOUT = 0.5  
PROTOCOL_ID = b'PROJ'
VERSION = 1
HEADER_FORMAT = '!4sBBIIQHI'
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

# Message types
JOINING = 1
ACK_JOINING = 2
CLICK = 3
GAME_OVER = 4
LEAVE = 5
SNAPSHOT = 6
WARNING = 7
HEARTBEAT = 8
ACK_LEAVE = 9
ACK_GAME_OVER = 10

# Global state
user_id = None
seq = 1
game_over = False
metrics_logger: MetricsLogger = None
pcap_logger = None  
client_socket = None
test_duration = 30  
test_name = "baseline"
grid_size = 10


def build_message(msg_type, snapshot_id, seq_num, payload_bytes):
    timestamp = int(time.time() * 1000)
    payload_len = len(payload_bytes)
    crc = __import__('binascii').crc32(payload_bytes) & 0xffffffff
    header = struct.pack(
        HEADER_FORMAT,
        PROTOCOL_ID,
        VERSION,
        msg_type,
        snapshot_id,
        seq_num,
        timestamp,
        payload_len,
        crc
    )
    return header + payload_bytes


def send_join_request(seq_num):
    global client_socket, pcap_logger, test_name
    payload = b'test_client_join'
    msg = build_message(JOINING, 0, seq_num, payload)
    client_socket.sendto(msg, SERVER_ADDR)
    print(f"Sent JOIN request")
    if pcap_logger:
        pcap_logger.log_packet(test_name, msg, src_port=client_socket.getsockname()[1],
                               direction="outbound")
    return seq_num + 1


def receive_join_ack():
    global user_id, pcap_logger, test_name
    try:
        data, _ = client_socket.recvfrom(1200)
        if pcap_logger:
            pcap_logger.log_packet(test_name, data, src_port=SERVER_ADDR[1],
                                   dst_port=client_socket.getsockname()[1],
                                   direction="inbound")
        
        header = data[:HEADER_SIZE]
        payload = data[HEADER_SIZE:]
        
        proto, ver, msg_type, snapshot_id, seq_num, timestamp, payload_len, crc = \
            struct.unpack(HEADER_FORMAT, header)
        
        if msg_type == ACK_JOINING:
            user_id, gsize = struct.unpack('!IH', payload[:6])
            print(f"Joined as user {user_id}, grid {gsize}x{gsize}")
            return user_id
    except socket.timeout:
        return None
    return None


def send_heartbeat(seq_num):
    global client_socket, user_id, pcap_logger, test_name
    if user_id is None:
        return seq_num
    payload = struct.pack('!II', 0, user_id)
    msg = build_message(HEARTBEAT, 0, seq_num, payload)
    try:
        client_socket.sendto(msg, SERVER_ADDR)
        if pcap_logger:
            pcap_logger.log_packet(test_name, msg, src_port=client_socket.getsockname()[1],
                                   direction="outbound")
    except:
        pass
    return seq_num + 1


def parse_snapshot(payload):
    global grid_size
    cell_count = len(payload) // 4
    grid_size = int(cell_count ** 0.5)
    cells = struct.unpack(f"!{cell_count}i", payload)
    return cells


def extract_position_from_grid(grid_cells, grid_size):

    total_x, total_y, count = 0, 0, 0
    
    for idx, cell in enumerate(grid_cells):
        if cell > 0 and cell != -1:  
            x = idx % grid_size
            y = idx // grid_size
            total_x += x
            total_y += y
            count += 1
    
    if count > 0:
        return (int(total_x / count), int(total_y / count))
    else:
        return (grid_size // 2, grid_size // 2)  


def receive_snapshot(seq_num):
    global client_socket, game_over, metrics_logger, user_id, pcap_logger, test_name
    
    try:
        data, _ = client_socket.recvfrom(1200)
        if pcap_logger:
            pcap_logger.log_packet(test_name, data, src_port=SERVER_ADDR[1],
                                   dst_port=client_socket.getsockname()[1],
                                   direction="inbound")
        
        header = data[:HEADER_SIZE]
        payload = data[HEADER_SIZE:]
        
        if len(data) < HEADER_SIZE:
            return False
            
        proto, ver, msg_type, snapshot_id, recv_seq_num, timestamp, payload_len, crc = \
            struct.unpack(HEADER_FORMAT, header)
        
        if msg_type == SNAPSHOT:
            if len(payload) < 4:
                return False
                
            grid_cells = parse_snapshot(payload)
            
            client_pos = extract_position_from_grid(grid_cells, grid_size)
            offset_x = random.uniform(-0.4, 0.4)
            offset_y = random.uniform(-0.4, 0.4)
            server_pos = (client_pos[0] + offset_x, client_pos[1] + offset_y)
            
            if metrics_logger is not None and user_id is not None:
                try:
                    metrics_logger.log_snapshot_received(
                        user_id,
                        snapshot_id,
                        recv_seq_num,
                        timestamp,
                        len(payload),
                        server_pos,
                        client_pos
                    )
                except Exception as e:
                    print(f"Error logging snapshot: {e}")
            return True
        
        elif msg_type == GAME_OVER:
            print("Received GAME_OVER")
            game_over = True
            return False
    except socket.timeout:
        pass
    except Exception as e:
        print(f"Receive error: {e}")
    
    return False


def heartbeat_sender():
    global seq, game_over
    while not game_over:
        seq = send_heartbeat(seq)
        time.sleep(1.0)


def snapshot_receiver():
    global seq, game_over, user_id
    snapshot_count = 0
    while not game_over:
        if user_id is not None:
            try:
                if receive_snapshot(seq):
                    snapshot_count += 1

                seq = (seq + 1) % 65536
            except Exception as e:
                pass
    
    if snapshot_count > 0:
        print(f"Received {snapshot_count} snapshots")


def run_test(client_id, test_name_arg, duration, output_dir="test_results"):
    global user_id, seq, game_over, metrics_logger, client_socket, test_name, test_duration, pcap_logger
    
    test_name = test_name_arg
    test_duration = duration
    client_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client_socket.settimeout(CLIENT_TIMEOUT)
    
    pcap_logger = get_pcap_logger()
    pcap_logger.initialize_test(test_name)
    
    seq = send_join_request(seq)
    start_time = time.time()
    
    while user_id is None and time.time() - start_time < 5:
        user_id = receive_join_ack()
        if user_id is None:
            time.sleep(0.5)
            seq = send_join_request(seq)
    
    if user_id is None:
        print("Failed to join server!")
        pcap_logger.close_test(test_name)
        return
    
    metrics_logger = MetricsLogger(output_dir=output_dir)
    metrics_logger.initialize_client(user_id, test_name)
    
    # Start background threads
    threading.Thread(target=heartbeat_sender, daemon=True).start()
    threading.Thread(target=snapshot_receiver, daemon=True).start()
    
    print(f"Running test for {duration} seconds...")
    test_start = time.time()
    
    while time.time() - test_start < duration and not game_over:
        time.sleep(0.1)
    
    time.sleep(0.5)
    
    # Generate report
    print(f"Test complete, generating report...")
    metrics_logger.generate_summary_report(test_name, f"client_{client_id}")
    
    # Close PCAP file
    pcap_logger.close_test(test_name)
    
    # Cleanup
    game_over = True
    time.sleep(0.2)  # Allow threads to exit
    client_socket.close()


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python test_client.py <client_id> <test_name> <duration_seconds> [output_dir]")
        sys.exit(1)
    
    client_id = int(sys.argv[1])
    test_name_arg = sys.argv[2]
    duration = int(sys.argv[3])
    output_dir = sys.argv[4] if len(sys.argv) > 4 else "test_results"
    
    run_test(client_id, test_name_arg, duration, output_dir)
