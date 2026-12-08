
import socket
import unittest
import time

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


    def test_set_get(self):
        with socket.create_connection(
            (HOST, PORT), timeout=3
        ) as client:

            with client.makefile("rb") as reader:

                # Send SET command
                set_request = (
                    b"*3\r\n"
                    b"$3\r\nSET\r\n"
                    b"$8\r\ntest-key\r\n"
                    b"$5\r\nhello\r\n"
                )

                client.sendall(set_request)

                # Verify SET response
                self.assertEqual(
                    reader.readline(),
                    b"+OK\r\n"
                )

                # Send GET command
                get_request = (
                    b"*2\r\n"
                    b"$3\r\nGET\r\n"
                    b"$8\r\ntest-key\r\n"
                )

                client.sendall(get_request)

                # Read RESP bulk string response
                length_line = reader.readline()
                self.assertEqual(length_line, b"$5\r\n")

                value = reader.read(5)
                terminator = reader.read(2)

                self.assertEqual(value, b"hello")
                self.assertEqual(terminator, b"\r\n")


    def test_del(self):
        with socket.create_connection(
            (HOST, PORT), timeout=3
        ) as client:

            with client.makefile("rb") as reader:

                # First, store a key
                set_request = (
                    b"*3\r\n"
                    b"$3\r\nSET\r\n"
                    b"$8\r\ntest-del\r\n"
                    b"$3\r\nbye\r\n"
                )

                client.sendall(set_request)
                self.assertEqual(reader.readline(), b"+OK\r\n")

                # Now delete the key
                del_request = (
                    b"*2\r\n"
                    b"$3\r\nDEL\r\n"
                    b"$8\r\ntest-del\r\n"
                )

                client.sendall(del_request)
                self.assertEqual(reader.readline(), b":1\r\n")

                # Verify that the key no longer exists
                get_request = (
                    b"*2\r\n"
                    b"$3\r\nGET\r\n"
                    b"$8\r\ntest-del\r\n"
                )

                client.sendall(get_request)
                self.assertEqual(reader.readline(), b"$-1\r\n")


    def test_ttl(self):
        with socket.create_connection(
            (HOST, PORT), timeout=3
        ) as client:

            with client.makefile("rb") as reader:

                # Store a key that expires after 300 milliseconds
                set_request = (
                    b"*5\r\n"
                    b"$3\r\nSET\r\n"
                    b"$7\r\nttl-key\r\n"
                    b"$4\r\ntemp\r\n"
                    b"$2\r\nPX\r\n"
                    b"$3\r\n300\r\n"
                )

                client.sendall(set_request)
                self.assertEqual(reader.readline(), b"+OK\r\n")

                # Verify the value exists before expiration
                get_request = (
                    b"*2\r\n"
                    b"$3\r\nGET\r\n"
                    b"$7\r\nttl-key\r\n"
                )

                client.sendall(get_request)

                # Read the returned bulk string
                self.assertEqual(reader.readline(), b"$4\r\n")
                self.assertEqual(reader.read(4), b"temp")
                self.assertEqual(reader.read(2), b"\r\n")

                # Wait 500 milliseconds
                time.sleep(0.5)

                # Verify the expired key is inaccessible
                client.sendall(get_request)
                self.assertEqual(reader.readline(), b"$-1\r\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
