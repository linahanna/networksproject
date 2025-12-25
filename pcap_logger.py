

import struct
import time
import os
import threading
from typing import Optional, Tuple, List
from collections import deque

# bytl3 pcaps inshallah

class PCAPLogger:
    

    PCAP_MAGIC = 0xa1b2c3d4  
    PCAP_VERSION_MAJOR = 2
    PCAP_VERSION_MINOR = 4
    SNAPLEN = 65535  
    
    LINKTYPE_RAW = 101  
    
    IPPROTO_UDP = 17
    
    def __init__(self, output_dir: str = "test_results"):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)
        
        self.pcap_files: dict = {}  
        self.packet_counts: dict = {}  
        self.lock = threading.Lock()
        
    def initialize_test(self, test_name: str) -> str:
        with self.lock:
            if test_name in self.pcap_files:
                return self.pcap_files[test_name][2]  
            
            pcap_path = os.path.join(
                self.output_dir,
                f"test_{test_name}_traffic.pcap"
            )
            
            # Write PCAP global header
            try:
                f = open(pcap_path, 'wb')
                self._write_pcap_global_header(f)
                f.flush()
                
                file_lock = threading.Lock()
                self.pcap_files[test_name] = (f, file_lock, pcap_path)
                self.packet_counts[test_name] = 0
                
                print(f"Initialized: {pcap_path}")
                return pcap_path
            except Exception as e:
                print(f"Failed to initialize (feh moshkela) {pcap_path}: {e}")
                raise
    
    def log_packet(self, test_name: str, packet_bytes: bytes,
                   src_ip: str = "127.0.0.1", dst_ip: str = "127.0.0.1",
                   src_port: int = 9001, dst_port: int = 9000,
                   direction: str = "outbound"):

        if test_name not in self.pcap_files:
            self.initialize_test(test_name)
        
        try:
            f, file_lock, _ = self.pcap_files[test_name]
            
            # el packet (IP + UDP + payload)
            ip_packet = self._build_ip_udp_packet(
                src_ip, dst_ip, src_port, dst_port, packet_bytes
            )
            
            with file_lock:
                self._write_pcap_packet_record(f, ip_packet)
                f.flush()
                
            self.packet_counts[test_name] = self.packet_counts.get(test_name, 0) + 1
            
        except Exception as e:
            print(f"Failed to log packet for {test_name}: {e}")
    
    def close_test(self, test_name: str):
        with self.lock:
            if test_name in self.pcap_files:
                f, _, pcap_path = self.pcap_files[test_name]
                try:
                    f.close()
                    count = self.packet_counts.get(test_name, 0)
                    print(f"Closed {pcap_path} ({count} packets)")
                except Exception as e:
                    print(f"Failed to close (moshkela tanya) {test_name}: {e}")
                finally:
                    del self.pcap_files[test_name]
    
    def close_all(self):
        with self.lock:
            for test_name in list(self.pcap_files.keys()):
                try:
                    f, _, pcap_path = self.pcap_files[test_name]
                    f.close()
                    count = self.packet_counts.get(test_name, 0)
                    print(f"Closed {pcap_path} ({count} packets)")
                except:
                    pass
            self.pcap_files.clear()
    
    @staticmethod
    def _write_pcap_global_header(f):
        header = struct.pack(
            '<IHHIIII',
            PCAPLogger.PCAP_MAGIC,
            PCAPLogger.PCAP_VERSION_MAJOR,
            PCAPLogger.PCAP_VERSION_MINOR,
            0,  
            0, 
            PCAPLogger.SNAPLEN,
            PCAPLogger.LINKTYPE_RAW  
        )
        f.write(header)
    
    @staticmethod
    def _write_pcap_packet_record(f, packet_bytes: bytes):
        timestamp_us = int(time.time() * 1_000_000)
        ts_sec = timestamp_us // 1_000_000
        ts_usec = timestamp_us % 1_000_000
        packet_len = len(packet_bytes)
        

        record_header = struct.pack(
            '<IIII',
            ts_sec,
            ts_usec,
            packet_len, 
            packet_len   
        )
        f.write(record_header)
        f.write(packet_bytes)
    
    @staticmethod
    def _build_ip_udp_packet(src_ip: str, dst_ip: str, src_port: int,
                             dst_port: int, payload: bytes) -> bytes:
        
        # Parse IP addresses
        src_ip_bytes = PCAPLogger._ip_string_to_bytes(src_ip)
        dst_ip_bytes = PCAPLogger._ip_string_to_bytes(dst_ip)
        
        # UDP header
        udp_length = 8 + len(payload)
        udp_header = struct.pack('!HHHH', src_port, dst_port, udp_length, 0)
        udp_packet = udp_header + payload
        
        # IPv4 header
        ip_total_length = 20 + udp_length
        
        # Build IP header
        ip_header_data = struct.pack(
            '!BHHHBBH',
            0x45, 
            0,     
            ip_total_length, 
            12345,  
            0,     
            64,     
            17      
        )
        
        ip_header = ip_header_data + b'\x00\x00' + src_ip_bytes + dst_ip_bytes
        
        checksum = PCAPLogger._calculate_checksum(ip_header)
        
        ip_header = ip_header_data + struct.pack('!H', checksum) + src_ip_bytes + dst_ip_bytes
        
        return ip_header + udp_packet
    
    @staticmethod
    def _ip_string_to_bytes(ip_str: str) -> bytes:
        parts = [int(x) for x in ip_str.split('.')]
        return struct.pack('!BBBB', *parts)
    
    @staticmethod
    def _calculate_checksum(data: bytes) -> int:
        checksum = 0
        
        for i in range(0, len(data), 2):
            if i + 1 < len(data):
                word = (data[i] << 8) + data[i + 1]
            else:
                word = data[i] << 8
            checksum += word
        
        while checksum >> 16:
            checksum = (checksum & 0xffff) + (checksum >> 16)
        
        return (~checksum) & 0xffff


_pcap_logger: Optional[PCAPLogger] = None


def get_pcap_logger() -> PCAPLogger:
    global _pcap_logger
    if _pcap_logger is None:
        _pcap_logger = PCAPLogger()
    return _pcap_logger
