import socket
import sys
import threading
import signal
import json
from urllib.parse import urlsplit
from heal.paths import set_path, get_path

HOSTNAME = "127.0.0.1"
PORT = 8000
ADDR = (HOSTNAME, PORT)

def shutdown(signum, frame):
    print("\nShutting down the proxy...")
    serverSocket.close()
    sys.exit(0)
    
signal.signal(signal.SIGINT, shutdown) 
serverSocket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
serverSocket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
serverSocket.bind(ADDR)
serverSocket.listen(10)
print("server is not listening on port 8000)")
def start():
    while True:
        clientSocket, client_address = serverSocket.accept()
        print(f"Connected to proxy successfully {client_address}")
        theThread = threading.Thread(target=proxy_thread, args=(clientSocket, client_address))
        theThread.daemon = True
        theThread.start()

def proxy_thread(conn, addr):
    request = conn.recv(1024)
    if not request:
        conn.close()
        return
    request = request.decode('utf-8')
    first_line = request.split('\n')[0].strip()
    url = first_line.split(' ')[1]
    modified_request = request.replace("users", "customers")
    modifyUrl = url.split('/')
    modifyUrl[-2] = 'customers'
    url = urlsplit("/".join(modifyUrl))
    target = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    target.settimeout(5000)
    port = url.port or 80
    target.connect((url.hostname, port))
    target.sendall(modified_request.encode('utf-8'))
    newDataResponse = {}
    
    data= target.recv(1024)
    data = data.decode('utf-8').split("\n")
    response = data[-1]
    response = json.loads(response)
    row1 = get_path(response,"id")
    set_path(newDataResponse, "id", row1)
    row2 = get_path(response,"customer.fullName")
    set_path(newDataResponse, "customer_name", row2)
    row3 = get_path(response,"totalAmount")
    set_path(newDataResponse, "amount", row3)
    contentLength = data[3]
    oldLength =  len(data[-1].encode('utf-8'))
    
    data[-1] = json.dumps(newDataResponse)
    newLength = len(data[-1].encode('utf-8'))
    contentLength = contentLength.replace(str(oldLength), str(newLength))
    data[3] = contentLength
    print("this is the content length ", contentLength)
    data = "\n".join(data)
    #data = "/n".join(data)
    print(data)
    if (len(data) > 0):
        conn.sendall(data.encode("utf-8")) # send to browser/client
    
    target.close()
    conn.close()
start()