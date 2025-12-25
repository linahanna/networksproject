import socket
import struct
import time
import threading
import os
import binascii
import heapq

try:
    from pcap_logger import get_pcap_logger
    PCAP_AVAILABLE = True
except ImportError:
    PCAP_AVAILABLE = False

# configuration
SERVER_ADDR = ('127.0.0.1', 9000)
CLIENT_TIMEOUT = 1.0

PROTOCOL_ID = b'PROJ'
VERSION = 1 
HEADER_FORMAT = '!4sBBIIQHI'
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

# messages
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

# socket
client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
client.settimeout(CLIENT_TIMEOUT)
user_id = None
seq = 1

# for pcap logging
pcap_logger = None
pcap_test_name = None

game_over = False
HEARTBEAT_INTERVAL = 1.0
PLAYOUT_DELAY_MS = 80 
last_snapshot_id = 0
last_snapshot_payload = b""
pending_snapshots = []
pending_lock = threading.Lock()


def build_message( msg_type, snapshot_id, seq_num, payload_bytes):
    timestamp = int(time.time()*1000)
    payload_len = len(payload_bytes)
    crc = binascii.crc32(payload_bytes) & 0xffffffff
    header = struct.pack(HEADER_FORMAT, PROTOCOL_ID, VERSION, msg_type, snapshot_id, seq_num, timestamp, payload_len, crc)
    return header + payload_bytes

# sending 
def send_join_request(seq_num):
    payload = b'mama bt2oolko la3ebooni m3ako'
    msg = build_message(JOINING, 0, seq_num, payload)
    client.sendto(msg, SERVER_ADDR)
    # try to log pcap
    if PCAP_AVAILABLE and pcap_logger and pcap_test_name:
        try:
            pcap_logger.log_packet(pcap_test_name, msg, src_port=client.getsockname()[1],
                                   direction="outbound")
        except:
            pass
    print("mmkn nb2a so7ab?")
    return seq_num + 1

def send_click(user_id, x, y, seq_num):
    payload = struct.pack('!II', x, y)
    msg = build_message(CLICK, 0, seq_num, payload)
    client.sendto(msg, SERVER_ADDR)
    
    if PCAP_AVAILABLE and pcap_logger and pcap_test_name:
        try:
            pcap_logger.log_packet(pcap_test_name, msg, src_port=client.getsockname()[1],
                                   direction="outbound")
        except:
            pass
    return seq_num + 1

def send_leave(user_id, seq_num):
    payload = struct.pack('!I', user_id)
    msg = build_message(LEAVE, 0, seq_num, payload)
    attempts = 3
    client.sendto(msg, SERVER_ADDR)

    if PCAP_AVAILABLE and pcap_logger and pcap_test_name:
        try:
            pcap_logger.log_packet(pcap_test_name, msg, src_port=client.getsockname()[1],
                                   direction="outbound")
        except:
            pass
    for _ in range(attempts):
        try:
            data, _ = client.recvfrom(1200)
            if PCAP_AVAILABLE and pcap_logger and pcap_test_name:
                try:
                    pcap_logger.log_packet(pcap_test_name, data, src_port=SERVER_ADDR[1],
                                           dst_port=client.getsockname()[1],
                                           direction="inbound")
                except:
                    pass
            header = data[:HEADER_SIZE]
            _, _, msg_type, _, _, _, _, _ = struct.unpack(HEADER_FORMAT, header)
            if msg_type == ACK_LEAVE:
                print("client Received ACK_LEAVE")
                break
        except socket.timeout:
            client.sendto(msg, SERVER_ADDR)
    print(f"client Leaving game")
    return seq_num + 1

def send_heartbeat(user_id, seq_num):
    # payload: last_snapshot_id, user_id 
    payload = struct.pack('!II', last_snapshot_id, user_id if user_id else 0)
    msg = build_message(HEARTBEAT, 0, seq_num, payload)
    try:
        client.sendto(msg, SERVER_ADDR)
        
    
        if PCAP_AVAILABLE and pcap_logger and pcap_test_name:
            try:
                pcap_logger.log_packet(pcap_test_name, msg, src_port=client.getsockname()[1],
                                       direction="outbound")
            except:
                pass
    except Exception:
        pass
    return seq_num + 1

def send_ack_game_over(user_id, seq_num):

    payload = struct.pack('!I', user_id)
    msg = build_message(ACK_GAME_OVER, 0, seq_num, payload)
    try:
        client.sendto(msg, SERVER_ADDR)

        if PCAP_AVAILABLE and pcap_logger and pcap_test_name:
            try:
                pcap_logger.log_packet(pcap_test_name, msg, src_port=client.getsockname()[1],
                                       direction="outbound")
            except:
                pass
        print("Sent ACK_GAME_OVER to server")
    except Exception:
        pass
    return seq_num + 1

# receiving
def receive_join_ack():
    global user_id
    try:
        data, _ = client.recvfrom(1200)
        if PCAP_AVAILABLE and pcap_logger and pcap_test_name:
            try:
                pcap_logger.log_packet(pcap_test_name, data, src_port=SERVER_ADDR[1],
                                       dst_port=client.getsockname()[1],
                                       direction="inbound")
            except:
                pass
        
        header = data[:HEADER_SIZE]
        payload = data[HEADER_SIZE:]

        proto, ver, msg_type, snapshot_id, seq_num, timestamp, payload_len, crc = struct.unpack(HEADER_FORMAT, header)
        # checksum 
        if binascii.crc32(payload) & 0xffffffff != crc:
            print("Dropped packet: CRC mismatch")
            return None
        if proto != PROTOCOL_ID or ver != VERSION:
            return None

        if  msg_type == ACK_JOINING:
            user_id, grid_size = struct.unpack('!IH', payload[:6])
            print(f"Joined as user {user_id} on grid {grid_size}×{grid_size}")
            return user_id
        elif msg_type == ACK_LEAVE:
            print("Received ACK_LEAVE")
            return None
        elif msg_type == ACK_GAME_OVER:

            print("Received ACK_GAME_OVER")
            return None
        return None
    except socket.timeout:
        return None
    
def handle_game_over(payload,user_id, seq):
    global game_over
    if len(payload) < 8:
        print(" GAME_OVER payload too short.")
        game_over = True
        return True

    winner_id, num_entries = struct.unpack_from('!II', payload, 0)
    expected_len = 8 + num_entries * 8
    if len(payload) != expected_len:
        print(f"GAME_OVER payload length mismatch: expected {expected_len} got {len(payload)}")

    scores = {}
    offset = 8
    for i in range(num_entries):
        if offset + 8 > len(payload):
            break
        pid, sc = struct.unpack_from('!II', payload, offset)
        scores[pid] = sc
        offset += 8

    # print winner + scoreboard
    print("\nGAME OVER ")
    print(f"winner: Player {winner_id}")
    print("Scores:")
    # sort by score desc then player id asc
    for pid, sc in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  Player {pid}: {sc} cells")
    
    seq = send_ack_game_over(user_id, seq)
    game_over = True
    return True

def print_grid(grid):
    print("Current grid:")
    for row in grid:
        print(" ".join(f"{cell:2d}" for cell in row))
    print()

# snapshots
def receive_snapshot(prev_snapshot, user_id, seq):
    global last_snapshot_id, last_snapshot_payload
    try:
        data, _ = client.recvfrom(1200)
        if PCAP_AVAILABLE and pcap_logger and pcap_test_name:
            try:
                pcap_logger.log_packet(pcap_test_name, data, src_port=SERVER_ADDR[1],
                                       dst_port=client.getsockname()[1],
                                       direction="inbound")
            except:
                pass
        
        header = data[:HEADER_SIZE]
        payload = data[HEADER_SIZE:]

        _, _, msg_type, snapshot_id, seq_num, timestamp, payload_len,crc = struct.unpack(HEADER_FORMAT, header)

        if msg_type == SNAPSHOT:
            if snapshot_id <= last_snapshot_id:
                return prev_snapshot, False # old snapshot
            if payload == last_snapshot_payload:
                last_snapshot_id = snapshot_id
                return prev_snapshot, False
            queue_snapshot_for_playout(snapshot_id, payload, timestamp)
            last_snapshot_id = snapshot_id
            last_snapshot_payload = payload
            cell_count = payload_len // 4
            grid_size = int(cell_count ** 0.5)
            cells = struct.unpack(f"!{cell_count}i", payload)
            grid = [cells[i * grid_size : (i + 1) * grid_size] for i in range(grid_size)]

            os.system("cls" if os.name == "nt" else "clear")
            print(f"Snapshot {snapshot_id}")
            print_grid(grid)
            return payload,False  


        elif msg_type == GAME_OVER:
            is_over = handle_game_over(payload,user_id, seq)
            return prev_snapshot, is_over

    except socket.timeout:
        pass
    return prev_snapshot,False

def queue_snapshot_for_playout(snapshot_id, payload, server_ts):
    now_ms = int(time.time() * 1000)
    apply_at = now_ms + PLAYOUT_DELAY_MS
    with pending_lock:
        heapq.heappush(pending_snapshots, (apply_at, snapshot_id, payload, server_ts))
        

# threads  
def snapshot_listener():
    global game_over
    global user_id
    global seq
    prev_snapshot = b""
    while game_over == False:
        prev_snapshot,game_over  = receive_snapshot(prev_snapshot, user_id, seq)

def heartbeat_thread(user_id, seq_start):
    seq = seq_start
    while not game_over:
        seq = send_heartbeat(user_id, seq)
        time.sleep(HEARTBEAT_INTERVAL)

def playout_thread():
    while not game_over:
        now_ms = int(time.time() * 1000)
        with pending_lock:
            if pending_snapshots and pending_snapshots[0][0] <= now_ms:
                _, sid, payload, server_ts = heapq.heappop(pending_snapshots)
                # print grid
                cell_count = len(payload) // 4
                grid_size = int(cell_count ** 0.5)
                cells = struct.unpack(f"!{cell_count}i", payload)
                grid = [cells[i * grid_size : (i + 1) * grid_size] for i in range(grid_size)]
                os.system("cls" if os.name == "nt" else "clear")
                print(f"Snapshot {sid} (applied)")
                print_grid(grid)
                continue
        time.sleep(0.005)


def main():
    seq = 1
    seq = send_join_request(seq)
    user_id = receive_join_ack()
    while user_id is None:
        time.sleep(0.5)
        print("EKSARO EL BAB!!!!")
        seq = send_join_request(seq)
        user_id = receive_join_ack()
        
    threading.Thread(target=snapshot_listener, daemon=True).start()
    threading.Thread(target=heartbeat_thread, args=(user_id, seq), daemon=True).start()
    threading.Thread(target=playout_thread, daemon=True).start()
    
    while not game_over:
        x = int(input("x: "))
        y = int(input("y: "))

        seq = send_click(user_id, x, y, seq)

if __name__ == "__main__":
    main()

