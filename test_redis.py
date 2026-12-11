import socket
import unittest
import time
from concurrent.futures import ThreadPoolExecutor
import threading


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

    def test_concurrent_clients(self):
        number_of_clients = 20

        # Make all clients start their requests together
        start_barrier = threading.Barrier(number_of_clients)

        def bulk_string(value):
            return (
                b"$" + str(len(value)).encode() +
                b"\r\n" + value + b"\r\n"
            )

        def client_task(client_id):
            key = f"concurrent-key-{client_id}".encode()
            value = f"concurrent-value-{client_id}".encode()

            set_request = (
                b"*3\r\n"
                + bulk_string(b"SET")
                + bulk_string(key)
                + bulk_string(value)
            )

            get_request = (
                b"*2\r\n"
                + bulk_string(b"GET")
                + bulk_string(key)
            )

            with socket.create_connection(
                (HOST, PORT), timeout=5
            ) as client:

                with client.makefile("rb") as reader:

                    # Wait until all clients are ready
                    start_barrier.wait(timeout=5)

                    # Store a unique key
                    client.sendall(set_request)
                    set_response = reader.readline()

                    # Retrieve the same key
                    client.sendall(get_request)

                    length_line = reader.readline()
                    actual_value = reader.read(len(value))
                    terminator = reader.read(2)

                    return (
                        set_response,
                        length_line,
                        actual_value,
                        terminator,
                        value
                    )

        # Run 20 clients simultaneously
        with ThreadPoolExecutor(
            max_workers=number_of_clients
        ) as executor:

            futures = [
                executor.submit(client_task, i)
                for i in range(number_of_clients)
            ]

            results = [
                future.result(timeout=10)
                for future in futures
            ]

        # Verify every client's results
        for set_response, length_line, actual_value, terminator, expected_value in results:

            self.assertEqual(set_response, b"+OK\r\n")

            expected_length = (
                b"$" + str(len(expected_value)).encode() + b"\r\n"
            )

            self.assertEqual(length_line, expected_length)
            self.assertEqual(actual_value, expected_value)
            self.assertEqual(terminator, b"\r\n")



    def test_concurrent_writes_same_key(self):
        number_of_clients = 20

        shared_key = b"shared-key"

        # Each client will write a different value
        values = [
            f"value-{i}".encode()
            for i in range(number_of_clients)
        ]

        # Make all clients ready before starting
        start_barrier = threading.Barrier(number_of_clients)

        def bulk_string(value):
            return (
                b"$" + str(len(value)).encode()
                + b"\r\n" + value + b"\r\n"
            )

        def client_task(client_id):
            value = values[client_id]

            # Every client writes to the SAME key
            set_request = (
                b"*3\r\n"
                + bulk_string(b"SET")
                + bulk_string(shared_key)
                + bulk_string(value)
            )

            with socket.create_connection(
                (HOST, PORT), timeout=5
            ) as client:

                with client.makefile("rb") as reader:

                    # Wait for all clients to be ready
                    start_barrier.wait(timeout=5)

                    # Send SET request
                    client.sendall(set_request)

                    # Receive server response
                    response = reader.readline()

                    return response

        # Launch all clients concurrently
        with ThreadPoolExecutor(
            max_workers=number_of_clients
        ) as executor:

            futures = [
                executor.submit(client_task, i)
                for i in range(number_of_clients)
            ]

            responses = [
                future.result(timeout=10)
                for future in futures
            ]

        # Verify that every SET operation succeeded
        for response in responses:
            self.assertEqual(response, b"+OK\r\n")

        # Now retrieve the final value of the shared key
        get_request = (
            b"*2\r\n"
            + bulk_string(b"GET")
            + bulk_string(shared_key)
        )

        with socket.create_connection(
            (HOST, PORT), timeout=5
        ) as client:

            with client.makefile("rb") as reader:

                client.sendall(get_request)

                length_line = reader.readline()

                # Verify that we received a bulk string
                self.assertTrue(length_line.startswith(b"$"))
                self.assertNotEqual(length_line, b"$-1\r\n")

                value_length = int(length_line[1:-2])

                actual_value = reader.read(value_length)
                terminator = reader.read(2)

                self.assertEqual(terminator, b"\r\n")

        # Final value must be one of the submitted values
        self.assertIn(actual_value, values)



    def test_rejects_unsupported_resp_type(self):
        # This is a RESP simple string, not an array of bulk strings
        request = b"+PING\r\n"

        with socket.create_connection(
            (HOST, PORT), timeout=3
        ) as client:

            with client.makefile("rb") as reader:

                # Send the unsupported request
                client.sendall(request)

                # Read the server's protocol error
                response = reader.readline()

                # Verify that the server rejected the request
                self.assertTrue(
                    response.startswith(b"-ERR Protocol error:"),
                    f"Unexpected response: {response!r}"
                )

                # Verify that the server closed the connection
                self.assertEqual(reader.read(1), b"")


    def test_rejects_negative_array_length(self):
        # Invalid RESP array length
        request = b"*-1\r\n"

        with socket.create_connection(
            (HOST, PORT), timeout=3
        ) as client:

            with client.makefile("rb") as reader:

                # Send malformed request
                client.sendall(request)

                # Receive protocol error
                response = reader.readline()

                # Verify that the server rejects it
                self.assertTrue(
                    response.startswith(b"-ERR Protocol error:"),
                    f"Unexpected response: {response!r}"
                )

                # Verify that the connection is closed
                self.assertEqual(reader.read(1), b"")


    def test_rejects_negative_bulk_length(self):
        # Invalid negative bulk-string length
        request = b"*1\r\n$-2\r\n"

        with socket.create_connection(
            (HOST, PORT), timeout=3
        ) as client:

            with client.makefile("rb") as reader:

                client.sendall(request)

                response = reader.readline()

                # Verify protocol error
                self.assertTrue(
                    response.startswith(b"-ERR Protocol error:"),
                    f"Unexpected response: {response!r}"
                )

                # Verify connection closed
                self.assertEqual(reader.read(1), b"")


    def test_rejects_incorrect_crlf(self):
        # PING has a four-byte payload, but its terminator is invalid
        request = b"*1\r\n$4\r\nPINGXX"

        with socket.create_connection(
            (HOST, PORT), timeout=3
        ) as client:

            with client.makefile("rb") as reader:

                client.sendall(request)

                response = reader.readline()

                # Verify protocol error
                self.assertTrue(
                    response.startswith(b"-ERR Protocol error:"),
                    f"Unexpected response: {response!r}"
                )

                # Verify connection closed
                self.assertEqual(reader.read(1), b"")


    def test_rejects_truncated_request(self):
        # Declare a four-byte payload but send only two bytes
        request = b"*1\r\n$4\r\nPI"

        with socket.create_connection(
            (HOST, PORT), timeout=3
        ) as client:

            with client.makefile("rb") as reader:

                client.sendall(request)

                # Tell the server no more request bytes are coming
                client.shutdown(socket.SHUT_WR)

                response = reader.readline()

                # Verify protocol error
                self.assertTrue(
                    response.startswith(b"-ERR Protocol error:"),
                    f"Unexpected response: {response!r}"
                )

                # Verify connection closed
                self.assertEqual(reader.read(1), b"")


class RespBoundaryTests(unittest.TestCase):
    ping = b"*1\r\n$4\r\nPING\r\n"

    def check_exchange(self, chunks, expected, closes=False):
        with socket.create_connection((HOST, PORT), timeout=5) as client:
            with client.makefile("rb") as reader:
                for chunk in chunks:
                    client.sendall(chunk)
                self.assertEqual(reader.read(len(expected)), expected)
                if closes:
                    self.assertEqual(reader.read(1), b"")

    def test_max_arguments(self):
        request = b"*1024\r\n$4\r\nPING\r\n" + b"$0\r\n\r\n" * 1023
        self.check_exchange([request, self.ping],
                            b"-ERR wrong number of arguments for 'ping' command\r\n+PONG\r\n")

    def test_too_many_arguments(self):
        self.check_exchange([b"*1025\r\n"],
                            b"-ERR Protocol error: too many command arguments\r\n", closes=True)

    def test_max_bulk_size(self):
        # A second argument reaches PING's arity check without storing the large value.
        self.check_exchange([b"*2\r\n$4\r\nPING\r\n$1048576\r\n", b"x" * 1048576, b"\r\n"],
                            b"-ERR wrong number of arguments for 'ping' command\r\n")

    def test_oversize_bulk(self):
        self.check_exchange([b"*1\r\n$1048577\r\n"],
                            b"-ERR Protocol error: bulk string is too large\r\n", closes=True)

    def test_max_length_line(self):
        self.check_exchange([b"*" + b"0" * 63 + b"1\r\n$4\r\nPING\r\n"], b"+PONG\r\n")

    def test_overlong_length_line(self):
        self.check_exchange([b"*" + b"0" * 64 + b"1\r\n"],
                            b"-ERR Protocol error: length line is too long\r\n", closes=True)

    def test_empty_key_and_value(self):
        self.check_exchange([b"*3\r\n$3\r\nSET\r\n$0\r\n\r\n$0\r\n\r\n",
                             b"*2\r\n$3\r\nGET\r\n$0\r\n\r\n",
                             b"*2\r\n$3\r\nDEL\r\n$0\r\n\r\n"],
                            b"+OK\r\n$0\r\n\r\n:1\r\n")

    def test_chunked_ping(self):
        self.check_exchange([b"*", b"1\r", b"\n$", b"4\r", b"\nP", b"IN", b"G\r", b"\n"],
                            b"+PONG\r\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
