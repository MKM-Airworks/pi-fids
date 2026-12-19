"""Opt-in authenticated console listener on one private LAN interface."""
import ipaddress
from http.server import ThreadingHTTPServer

PRIVATE_NETWORKS=tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))


def validate_listener(host, subnet, port, authenticated):
    address=ipaddress.ip_address(host)
    network=ipaddress.ip_network(subnet,strict=True)
    if not authenticated:raise ValueError('LAN console requires manager authentication')
    if address.version!=4 or not any(address in n and network.subnet_of(n) for n in PRIVATE_NETWORKS):
        raise ValueError('Use an explicit private IPv4 interface and subnet')
    if address not in network or address in (network.network_address,network.broadcast_address) or network.prefixlen>30:
        raise ValueError('LAN interface must belong to the permitted subnet')
    if type(port) is not int or not 1024<=port<=65535:raise ValueError('Invalid LAN console port')
    return address,network


def client_networks(primary, additional):
    """Accept only explicit, canonical private IPv4 ranges from site configuration."""
    if not isinstance(additional, (list, tuple)):
        raise ValueError('additionalAllowedSubnets must be a list of private IPv4 subnets')
    networks = [primary]
    for value in additional:
        if not isinstance(value, str):
            raise ValueError('Expected a private IPv4 subnet string')
        network = ipaddress.IPv4Network(value, strict=True)
        if not any(network.subnet_of(private) for private in PRIVATE_NETWORKS):
            raise ValueError('Additional console subnet must be private')
        networks.append(network)
    return networks


def create_listener(host, subnet, port, authenticated, manager_handler, additional_subnets=()):
    address,network=validate_listener(host,subnet,port,authenticated)
    networks = client_networks(network, additional_subnets)
    expected=str(address)+':'+str(port)
    class LanManager(manager_handler):
        def allowed(self):
            try:client=ipaddress.ip_address(self.client_address[0])
            except ValueError:return False
            return any(client in allowed for allowed in networks) and self.headers.get('Host')==expected
        def do_GET(self):
            if not self.allowed():return self.send(403,{'error':'Console LAN access denied'})
            return super().do_GET()
        def do_POST(self):
            if not self.allowed():return self.send(403,{'error':'Console LAN access denied'})
            return super().do_POST()
    return ThreadingHTTPServer((str(address),port),LanManager)
