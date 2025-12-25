import socket
import struct
import time
import threading
import random
import binascii


# configuration
HOST = '0.0.0.0'
PORT = 9000
GRID_SIZE = 10      
UPDATE_RATE = 40      
PROTOCOL_ID = b'PROJ'
VERSION = 1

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

HEADER_FORMAT = '!4sBBIIQHI'
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

UNCLAIMED = -1
PENDING = 0
clients = {}       
next_user_id = 1
snapshot_id = 0
seq_counter = 1
lock = threading.Lock()
HEARTBEAT_TIMEOUT = 10.0
ALPHA_RTT = 0.125
MIN_RTO = 0.1
game_over=False

grid = [[UNCLAIMED for _ in range(GRID_SIZE)] for _ in range(GRID_SIZE)]


def build_message(msg_type, snapshot_id, seq_num, payload_bytes):
    timestamp = int(time.time() * 1000)
    payload_len = len(payload_bytes)
    crc = binascii.crc32(payload_bytes) & 0xffffffff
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


def parse_header(data):
    if len(data) < HEADER_SIZE:
        return None
    return struct.unpack(HEADER_FORMAT, data[:HEADER_SIZE])


def handle_join(data, addr):
    global next_user_id, seq_counter
    payload = b'mama bt2oolko la3ebooni m3ako'
    print(f"Join request from {addr} ({len(payload)} bytes)")
    user_id = next_user_id
    next_user_id += 1

    # Save client
    clients[user_id] = {
        'addr': addr,
        'last_seq': 0,
        'last_heartbeat': time.time(),
        'rtt_est': None,
        'last_snapshot_id': 0,
        'last_payload': b'',
    }

    # Build ACK_JOINING
    payload = struct.pack('!IH', user_id, GRID_SIZE)
    msg = build_message(ACK_JOINING, 0, seq_counter, payload)
    seq_counter += 1
    server.sendto(msg, addr)
    print(f"Sent ACK_JOINING to {addr} — user_id={user_id}")
    broadcast_snapshot()  

# def send_game_over(winner_id):
#     global seq_counter
#     payload = struct.pack('!I', winner_id)
#     msg = build_message(GAME_OVER, 0, seq_counter, payload)
#     seq_counter += 1

#     for uid, addr in clients.items():
#         server.sendto(msg, addr)


def handle_click(data, addr, payload, timestamp):
    global seq_counter

    x, y = struct.unpack('!II', payload)
    print(f"click recieved")
    with lock:
        user_id = next((uid for uid, info in clients.items() if info['addr'] == addr), None)
        if user_id is None:
            print(f"uid is none")
            return

        cell = grid[y][x]

        # CASE 1 — UNCLAIMED: mark as pending
        if cell == UNCLAIMED:
            grid[y][x] = ("pending", user_id, timestamp)
            print(f"User {user_id} set cell ({x},{y}) as PENDING at {timestamp}")
            threading.Timer(0.1, finalize_acquire, args=(x%GRID_SIZE, y%GRID_SIZE)).start()
            broadcast_snapshot()
            return

        # CASE 2 — already pending
        if isinstance(cell, tuple) and cell[0] == "pending":
            _, current_user, current_ts = cell
            if timestamp < current_ts:  
                grid[y][x] = ("pending", user_id, timestamp)
                print(f"Conflict: User {user_id} replaced User {current_user} (earlier timestamp)")
                threading.Timer(0.1, finalize_acquire, args=(x, y)).start()
                broadcast_snapshot()
            else:
                print(f"Conflict: User {user_id} lost to User {current_user} (later timestamp)")
            return

        # CASE 3 — acquired, ignore
        if isinstance(cell, tuple) and cell[0] == "acquired":
            print(f"Cell ({x},{y}) already acquired, ignoring click from User {user_id}")
            return

def handle_heartbeat(data, addr, payload):
    if len(payload) < 8:
        return
    last_snap_id, user_id = struct.unpack('!II', payload)
    
    with lock:
        uid = next((u for u, i in clients.items() if i['addr'] == addr), None)
        if uid:
            clients[uid]['last_heartbeat'] = time.time()
            clients[uid]['last_snapshot_id'] = last_snap_id
            #print(f"Heartbeat from User {uid} at {addr} (last_snap={last_snap_id})")

def finalize_acquire(x, y):
    with lock:
        cell = grid[y%GRID_SIZE][x%GRID_SIZE]
        if isinstance(cell, tuple) and cell[0] == "pending":
            _, user_id, ts = cell
            grid[y%GRID_SIZE][x%GRID_SIZE] = ("acquired", user_id)
            print(f"Cell ({x},{y}) acquired by User {user_id}")
            broadcast_snapshot()
            check_game_over()

def handle_leave(data, addr, payload):
    global snapshot_id, seq_counter

    if len(payload) < 4:
        print(f"Invalid LEAVE payload from {addr}")
        return
    (user_id,) = struct.unpack('!I', payload[:4])

    print(f"User {user_id} is LEAVING... freeing cells!")

    freed = 0
    with lock: 
        if user_id in clients:
            del clients[user_id]

        for y in range(GRID_SIZE):
            for x in range(GRID_SIZE):
                if grid[y][x] != UNCLAIMED and grid[y][x][1]== user_id:
                    grid[y][x] = UNCLAIMED 
                    freed += 1

    ack_payload = struct.pack('!I', user_id)
    ack_msg = build_message(ACK_LEAVE, 0, seq_counter, ack_payload)
    seq_counter += 1
    try:
        server.sendto(ack_msg, addr)
    except Exception:
        pass

    print(f"{freed} cells owned by User {user_id}")

    broadcast_snapshot()

def broadcast_snapshot():
    global snapshot_id, seq_counter
    snapshot_id += 1

    flat = []
    for row in grid:
        for cell in row:
            if cell == UNCLAIMED:
                flat.append(-1)
            elif isinstance(cell, tuple):
                state = cell[0]
                if state == "pending":
                    flat.append(0) 
                elif state == "acquired":
                    flat.append(int(cell[1]))  
                else:
                    flat.append(-1)
            elif isinstance(cell, int):
                flat.append(cell)
            else:
                print(f"Unknown cell type {cell}, forcing -1")
                flat.append(-1)

    assert all(isinstance(x, int) for x in flat), f"Non-int in grid: {flat}"

    payload = struct.pack(f'!{GRID_SIZE * GRID_SIZE}i', *flat)
    msg = build_message(SNAPSHOT, snapshot_id, seq_counter, payload)
    seq_counter += 1

    for uid, info in list(clients.items()):
        addr = info['addr']
        if info.get('last_payload') == payload and info.get('last_snapshot_id') == snapshot_id:
            continue
        try:
            server.sendto(msg, addr)
            info['last_payload'] = payload
            info['last_snapshot_id'] = snapshot_id
        except Exception:
            pass

    # if snapshot_id % 10 == 0:
    #     print(f"Broadcast snapshot {snapshot_id} to {len(clients)} clients.")

def check_game_over():
    flat = [c for row in grid for c in row]
    for c in flat:
        if c == UNCLAIMED or (isinstance(c, tuple) and c[0] == "pending"):
            return  

    # initialize all connected players with score 0
    scores = {uid: 0 for uid in clients.keys()}

    # count acquired cells
    for row in grid:
        for cell in row:
            if isinstance(cell, tuple) and cell[0] == "acquired":
                uid = cell[1]
                scores[uid] += 1

    if scores:
        send_game_over_with_retries(scores)

def send_game_over_with_retries(scores_dict, max_retries=3):
    global seq_counter
    if not scores_dict:
        return

    max_score = max(scores_dict.values())
    winners = [uid for uid, s in scores_dict.items() if s == max_score]
    winner_id = min(winners)
    
    entries = list(scores_dict.items())
    num_entries = len(entries)
    payload = struct.pack('!II', winner_id, num_entries)
    for pid, sc in entries:
        payload += struct.pack('!II', pid, sc)

    attempts = 0
    pending_acks = set(clients.keys())
    while attempts < max_retries and pending_acks:
        msg = build_message(GAME_OVER, 0, seq_counter, payload)
        seq_counter += 1
        for uid in list(pending_acks):
            info = clients.get(uid)
            if not info:
                pending_acks.discard(uid)
                continue
            try:
                server.sendto(msg, info['addr'])
            except Exception:
                pass
        # wait for ACKs
        time.sleep(0.25)
        try:
            while True:
                data, addr = server.recvfrom(1200)
                header = parse_header(data)
                if not header:
                    continue
                _, _, msg_type, _, _, _, _, _ = header
                if msg_type == ACK_GAME_OVER:
                    payload = data[HEADER_SIZE:]
                    if len(payload) >= 4:
                        (acked_uid,) = struct.unpack('!I', payload[:4])
                        pending_acks.discard(acked_uid)
                    game_over = True
        except socket.timeout:
            pass
        attempts += 1
    print(f"GAME_OVER sent; pending acks: {pending_acks}")


def send_game_over(scores_dict):

    global seq_counter
    if not scores_dict:
        return

    # determine winner (highest score, tie -> smallest player_id)
    max_score = max(scores_dict.values())
    winners = [uid for uid, s in scores_dict.items() if s == max_score]
    winner_id = min(winners)

    # prepare payload
    entries = list(scores_dict.items())  
    num_entries = len(entries)
    payload = struct.pack('!II', winner_id, num_entries)
    for pid, sc in entries:
        payload += struct.pack('!II', pid, sc)

    msg = build_message(GAME_OVER, 0, seq_counter, payload)
    seq_counter += 1

    for addr in clients.values():
        try:
            server.sendto(msg, addr)
        except Exception:
            pass

    print(f"GAME OVER! Winner: {winner_id}  Scores: {scores_dict}")



# threads
def snapshot_thread():
    while game_over==False:
        time.sleep(1 / UPDATE_RATE)
        if clients:
            broadcast_snapshot()

def client_monitor():
    while True:
        now = time.time()
        with lock:
            to_remove = [uid for uid,info in clients.items() if now - info.get('last_heartbeat',0) > HEARTBEAT_TIMEOUT]
            for uid in to_remove:
                addr = clients[uid]['addr']
                del clients[uid]
                print(f"Client {uid} at {addr} timed out (no heartbeat).")
        time.sleep(1.0)

def main():
    global server
    import sys
    sys.stdout.flush()
    sys.stderr.flush()
    
    try:
        server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((HOST, PORT))
        server.settimeout(0.1)
        print(f"Listening on {HOST}:{PORT}")
        sys.stdout.flush()
    except Exception as e:
        print(f"Failed to start: {e}")
        sys.stdout.flush()
        return

    threading.Thread(target=snapshot_thread, daemon=True).start()
    threading.Thread(target=client_monitor, daemon=True).start()
    while True:
        try:
            data, addr = server.recvfrom(1200)
        except socket.timeout:
            continue

        header = parse_header(data)
        if not header:
            continue

        proto, ver, msg_type, snap_id, seq_num, timestamp, payload_len, crc = header
        payload = data[HEADER_SIZE:]
        if binascii.crc32(payload) & 0xffffffff != crc:
            print(f"Dropped packet from {addr}: CRC mismatch")
            continue
        
        # Validate header
        if proto != PROTOCOL_ID or ver != VERSION:
            print("Invalid protocol/version.")
            continue
        
        # Get current time for RTT calculation
        now_ms = int(time.time() * 1000)
        with lock:
            uid = next((u for u,i in clients.items() if i['addr'] == addr), None)
            if uid:
                info = clients[uid]
                measured_rtt = max(0, (now_ms - timestamp) / 1000.0)
                prev = info.get('rtt_est')
                if prev is None:
                    info['rtt_est'] = measured_rtt
                else:
                    info['rtt_est'] = (1 - ALPHA_RTT) * prev + ALPHA_RTT * measured_rtt
                info['last_seq'] = seq_num
                info['last_heartbeat'] = time.time()
        
        if msg_type == JOINING:
            handle_join(data, addr)
        elif msg_type == CLICK:
            handle_click(data, addr, payload, timestamp)
        elif msg_type == LEAVE:
            handle_leave(data, addr, payload)
        elif msg_type == HEARTBEAT:
            handle_heartbeat(data, addr, payload)
        else:
            print(f"Unknown msg_type {msg_type} from {addr}")

if __name__ == "__main__":
    main()
