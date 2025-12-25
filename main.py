import tkinter as tk
import threading
import time
import sys
import os
import struct


from server import main as server_main
from clientSide import (
    send_join_request, receive_join_ack, send_click, send_leave,
    PROTOCOL_ID, VERSION, HEADER_FORMAT, HEADER_SIZE,
    SNAPSHOT, GAME_OVER, CLIENT_TIMEOUT, SERVER_ADDR,
    client as udp_client, game_over as client_game_over
)
import clientSide
import network
from game import GameScreen
import socket
import binascii

_server_started = False

class ClientWrapper:
    def __init__(self):
        self.on_grid_update = None
        self.on_game_over = None
        self.user_id = None
        self.seq = 1
        self.client_socket = None  

    def initialize(self):
        clientSide.user_id = None
        clientSide.seq = 1
        clientSide.game_over = False
        clientSide.last_snapshot_id = 0
        clientSide.last_snapshot_payload = b""
        clientSide.pending_snapshots = []
        
        clientSide.client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        clientSide.client.settimeout(clientSide.CLIENT_TIMEOUT)
        self.client_socket = clientSide.client  
        
        # Send join request
        self.seq = send_join_request(self.seq)
        self.user_id = receive_join_ack()
        
        # Retry join if needed
        retries = 0
        while self.user_id is None and retries < 10:
            time.sleep(0.5)
            print(f"Retrying join... (attempt {retries + 1})")
            self.seq = send_join_request(self.seq)
            self.user_id = receive_join_ack()
            retries += 1
        
        if self.user_id is None:
            raise Exception("Failed to join game after 10 retries - server may not be running")
        
        print(f"joined as user {self.user_id}")
        
        clientSide.user_id = self.user_id
        clientSide.seq = self.seq
        
        # Start background threads
        threading.Thread(target=self._snapshot_listener_wrapper, daemon=True).start()
        threading.Thread(target=self._heartbeat_thread_wrapper, daemon=True).start()
        threading.Thread(target=self._playout_thread_wrapper, daemon=True).start()

    def _snapshot_listener_wrapper(self):
        print("snapshot listener started")
        while not clientSide.game_over:
            try:
                data, _ = self.client_socket.recvfrom(1200)
                header = data[:HEADER_SIZE]
                payload = data[HEADER_SIZE:]
                
                proto, ver, msg_type, snapshot_id, seq_num, timestamp, payload_len, crc = struct.unpack(HEADER_FORMAT, header)
                print(f"snapshot listener Received msg_type={msg_type}, snapshot_id={snapshot_id}, payload_len={payload_len}")
                
                if binascii.crc32(payload) & 0xffffffff != crc:
                    print(f"snapshot listener CRC mismatch, dropping packet")
                    continue
                
                if msg_type == SNAPSHOT:
     
                    cell_count = payload_len // 4
                    grid_size = int(cell_count ** 0.5)
                    cells = struct.unpack(f"!{cell_count}i", payload)
                    grid = [list(cells[i * grid_size : (i + 1) * grid_size]) for i in range(grid_size)]
                    
                    print(f"snapshot listener Grid update received, size={grid_size}x{grid_size}")
                    # Call the callback
                    if self.on_grid_update:
                        self.on_grid_update(grid)
                    else:
                        print("snapshot listener on_grid_update callback is None!")
                
                elif msg_type == GAME_OVER:
                    print(f"Game over message received")
                    # Parse game over payload
                    if len(payload) >= 8:
                        winner_id, num_entries = struct.unpack_from('!II', payload, 0)
                        if self.on_game_over:
                            self.on_game_over(winner_id)
                    clientSide.game_over = True
            except socket.timeout:
                pass
            except Exception as e:
                print(f"error: {e}")

    def _heartbeat_thread_wrapper(self):
        while not clientSide.game_over:
            try:
                from clientSide import send_heartbeat
                clientSide.seq = send_heartbeat(self.user_id, clientSide.seq)
                time.sleep(1.0)
            except Exception as e:
                print(f"error in heartbeat: {e}")

    def _playout_thread_wrapper(self):
        import heapq
        while not clientSide.game_over:
            try:
                now_ms = int(time.time() * 1000)
                with clientSide.pending_lock:
                    if clientSide.pending_snapshots and clientSide.pending_snapshots[0][0] <= now_ms:
                        _, sid, payload, server_ts = heapq.heappop(clientSide.pending_snapshots)
                time.sleep(0.005)
            except Exception as e:
                print(f"error in playout: {e}")

    def click(self, x, y):
        print(f"Sending click at ({x}, {y})")
        print(f"user_id={self.user_id}, seq={clientSide.seq}")
        clientSide.seq = send_click(self.user_id, x, y, clientSide.seq)
        print(f"Click sent, new seq={clientSide.seq}")

    def leave(self):
        clientSide.seq = send_leave(self.user_id, clientSide.seq)


def start_server():
    global _server_started
    if _server_started:
        print("Server already started, skipping server startup")
        return
    
    _server_started = True
    print("Starting server...")
    try:
        server_main()
    except OSError as e:
        if "10048" in str(e) or "Address already in use" in str(e):
            print(f"Port 9000 already in use - assuming server is already running")
        else:
            print(f"Server error: {e}")
    except Exception as e:
        print(f"Server error: {e}")


def start_game():

    print("Starting game GUI...")
    
    # Create client wrapper
    client_wrapper = ClientWrapper()
    
    # Initialize client 
    try:
        client_wrapper.initialize()
    except Exception as e:
        print(f"Failed to initialize client: {e}")
        return
    
    network.client.set_actual_client(client_wrapper)
    
    # run GUI
    root = tk.Tk()
    game_screen = GameScreen(root, player_id=client_wrapper.user_id)
    root.mainloop()
    
    # Cleanup 
    try:
        client_wrapper.leave()
    except:
        pass


if __name__ == "__main__":

    print("Connecting to server on 127.0.0.1:9000...")
    time.sleep(1)
    
    # Start the game
    start_game()
