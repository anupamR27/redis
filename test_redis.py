import socket
import unittest

HOST = "127.0.0.1"
PORT = 6379


class RedisServerTests(unittest.TestCase):

    def test_ping(self):
        # RESP-formatted PING request
        request = b"*1\r\n$4\r\nPING\r\n"

        # Connect to our Java Redis server
        with socket.create_connection(
            (HOST, PORT), timeout=3
        ) as client:

            client.sendall(request)

            with client.makefile("rb") as reader:
                response = reader.readline()

        # Verify the server's response
        self.assertEqual(response, b"+PONG\r\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
