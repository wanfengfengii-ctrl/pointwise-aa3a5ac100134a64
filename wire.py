import http.client
import json
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit


class Problem(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def text(value):
    if not isinstance(value, str) or not value or value.strip() != value:
        raise Problem(400, 'invalid_identifier')
    return value


def fields(data, *names):
    if not isinstance(data, dict) or data.keys() != set(names):
        raise Problem(400, 'invalid_fields')
    return tuple(data[name] for name in names)


def identifiers(data, *names):
    return tuple(map(text, fields(data, *names)))


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def loopback_url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != 'http' or parsed.netloc != f'127.0.0.1:{parsed.port}'
            or not parsed.port or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
        raise ValueError('expected an HTTP URL on 127.0.0.1 with a port')
    return value.rstrip('/')


def exchange(url, data=None, *, headers=None, timeout=0.8):
    headers = dict(headers or {})
    body = None
    if data is not None:
        headers['Content-Type'] = 'application/json'
        body = encode(data).encode('utf-8')
    request = urllib.request.Request(url, data=body, headers=headers)
    try:
        try:
            response = urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError):
        return None


class JsonHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.handle_json('GET')

    def do_POST(self):
        self.handle_json('POST')

    def handle_json(self, method):
        try:
            url = urlsplit(self.path)
            query = parse_qs(url.query, keep_blank_values=True)
            if method == 'GET':
                if any(len(values) != 1 for values in query.values()):
                    raise Problem(400, 'invalid_query')
                data = {name: values[0] for name, values in query.items()}
            else:
                if url.query:
                    raise Problem(400, 'invalid_query')
                data = self.read_body()
            self.dispatch_json(method, url.path, data)
        except Problem as error:
            self.send_json(error.status, {'error': error.code})

    def read_body(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 262144:
                raise Problem(400, 'invalid_body_length')
            return json.loads(self.rfile.read(length).decode('utf-8'))
        except ValueError as error:
            raise Problem(400, 'invalid_json') from error

    def dispatch_json(self, method, path, data):
        status, result = self.route(method, path, data)
        self.send_json(status, result)

    def send_json(self, status, result):
        body = encode(result).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def log_message(self, format, *args):
        pass
