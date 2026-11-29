from urllib.parse import urlencode

from wire import Problem, exchange, loopback_url, text


class GateLink:
    def __init__(self, addresses, *, timeout=0.8):
        if len(addresses) != 2:
            raise ValueError('configure two distinct gates')
        self.addresses = {text(gate): loopback_url(url) for gate, url in addresses.items()}
        if len(set(self.addresses.values())) != 2:
            raise ValueError('each gate needs its own address')
        self.timeout = timeout

    def require_gate(self, gate):
        if gate not in self.addresses:
            raise Problem(400, 'unknown_gate')

    def _exchange(self, gate, path, data=None):
        self.require_gate(gate)
        response = exchange(self.addresses[gate] + path, data, timeout=self.timeout)
        if response is None or response[0] != 200 or not isinstance(response[1], dict):
            return None
        return response[1]

    def deliver_permit(self, permit):
        return self._exchange(permit['gate'], '/internal/permit', permit)

    def read_outcome(self, gate, permit):
        query = urlencode({'permit': permit})
        return self._exchange(gate, '/internal/outcome?' + query)

    def settle_permit(self, gate, permit):
        return self._exchange(gate, '/internal/settle', {'permit': permit})

    def finish_match(self, gate, match, recorded_ns):
        return self._exchange(gate, '/internal/finish',
                              {'match': match, 'recorded_ns': recorded_ns})
