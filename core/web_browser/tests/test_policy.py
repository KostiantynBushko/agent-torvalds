"""
The tests of the egress policy - the layer that decides whether a URL is
fetched at all.

The resolver is a table, so nothing here asks a name server anything.
The addresses below are the classes the policy exists for: the loopback
port the model server listens on, the metadata endpoint of a cloud
machine, and the IPv6 spelling of an IPv4 loopback that a check of the
string alone calls public.
"""

import pytest

from ..model import BadScheme, HttpError, NonHtmlContent, PrivateAddress, RedirectLoop, TooLarge
from ..policy import (
    DEFAULT_MAX_REDIRECTS,
    EgressPolicy,
    ValidatedUrl,
    address_class,
)
from .fixtures import METADATA_ADDRESS, PUBLIC_ADDRESS, PUBLIC_ADDRESS_V6, resolver_answering


def policy_for(addresses, **kwargs) -> EgressPolicy:
    """Build a policy whose resolver answers from a table.

    Args:
        addresses: The addresses of ``example.com``, or a mapping of host
            to addresses.
        **kwargs: Everything else the policy takes.

    Returns:
        The policy, with the resolver in place of the system one.
    """
    table = addresses if isinstance(addresses, dict) else {"example.com": addresses}
    return EgressPolicy(resolver=resolver_answering(table), **kwargs)


class TestTheAddressClasses:
    """The address a host resolves to is the thing that matters."""

    @pytest.mark.parametrize(
        "address, expected",
        [
            ("0.0.0.0", "unspecified"),
            ("127.0.0.1", "loopback"),
            ("127.10.20.30", "loopback"),
            ("169.254.169.254", "link-local"),
            ("10.1.2.3", "private"),
            ("172.16.5.4", "private"),
            ("192.168.0.5", "private"),
            ("224.0.0.1", "multicast"),
            ("240.0.0.1", "reserved"),
            ("::", "unspecified"),
            ("::1", "loopback"),
            ("fe80::1", "link-local"),
            ("fc00::1", "unique-local"),
            ("ff02::1", "multicast"),
        ],
    )
    def test_a_refused_class_is_named(self, address, expected):
        assert address_class(address) == expected

    @pytest.mark.parametrize("address", [PUBLIC_ADDRESS, PUBLIC_ADDRESS_V6, "8.8.8.8"])
    def test_a_public_address_has_no_class(self, address):
        assert address_class(address) is None

    def test_an_ipv4_address_written_the_ipv6_way_is_still_refused(self):
        # "::ffff:127.0.0.1" is loopback in a coat, and the coat is what a
        # check of the IPv6 spelling alone would be fooled by.
        named = address_class("::ffff:127.0.0.1")
        assert named is not None
        assert "loopback" in named

    def test_an_ipv4_mapped_private_address_is_refused_too(self):
        assert "private" in (address_class("::ffff:10.0.0.1") or "")

    def test_a_string_that_is_not_an_address_raises(self):
        with pytest.raises(ValueError):
            address_class("example.com")


class TestTheScheme:
    """``http`` and ``https``, and nothing else has a port and a policy."""

    @pytest.mark.parametrize("url", ["http://example.com/", "https://example.com/"])
    def test_the_web_is_fetched(self, url):
        resolved = policy_for([PUBLIC_ADDRESS]).resolve(url)
        assert resolved.address == PUBLIC_ADDRESS

    @pytest.mark.parametrize(
        "url",
        [
            "file:///etc/passwd",
            "ftp://example.com/x",
            "gopher://example.com/",
            "data:text/html,<p>x</p>",
            "dict://example.com:2628/",
            "javascript:alert(1)",
        ],
    )
    def test_a_scheme_that_is_not_the_web_is_refused_by_name(self, url):
        with pytest.raises(BadScheme) as refusal:
            policy_for([PUBLIC_ADDRESS]).resolve(url)
        assert "http:" in str(refusal.value) and "https:" in str(refusal.value)

    def test_a_url_without_a_scheme_is_refused(self):
        with pytest.raises(BadScheme):
            policy_for([PUBLIC_ADDRESS]).resolve("example.com/page")

    def test_a_url_without_a_host_is_refused(self):
        with pytest.raises(BadScheme) as refusal:
            policy_for([PUBLIC_ADDRESS]).resolve("http:///page")
        assert "no host" in str(refusal.value)

    def test_a_port_that_is_not_a_number_is_refused(self):
        with pytest.raises(BadScheme):
            policy_for([PUBLIC_ADDRESS]).resolve("http://example.com:not-a-port/")


class TestTheAddress:
    """Refused after resolution, on the address and not on the name."""

    @pytest.mark.parametrize(
        "address", ["127.0.0.1", "10.0.0.1", "192.168.1.1", METADATA_ADDRESS, "::1", "fc00::1"]
    )
    def test_a_host_that_resolves_inside_the_machine_is_refused(self, address):
        with pytest.raises(PrivateAddress) as refusal:
            policy_for([address]).resolve("http://example.com/")
        assert address in str(refusal.value)

    def test_the_refusal_names_the_class(self):
        with pytest.raises(PrivateAddress) as refusal:
            policy_for([METADATA_ADDRESS]).resolve("http://example.com/")
        assert "link-local" in str(refusal.value)

    def test_a_host_that_answers_public_and_private_is_refused_outright(self):
        # The policy does not pick the harmless half of a hostname.
        with pytest.raises(PrivateAddress):
            policy_for([PUBLIC_ADDRESS, "127.0.0.1"]).resolve("http://example.com/")

    def test_a_host_that_does_not_resolve_is_an_http_error_with_no_status(self):
        with pytest.raises(HttpError) as refusal:
            policy_for(["127.0.0.1"]).resolve("http://nobody.example.org/")
        assert refusal.value.status == 0
        assert "could not be resolved" in str(refusal.value)

    def test_a_host_with_no_address_is_an_http_error_too(self):
        with pytest.raises(HttpError):
            policy_for({"example.com": []}).resolve("http://example.com/")

    def test_the_resolver_is_asked_for_the_host_and_the_port(self):
        resolver = resolver_answering({"example.com": [PUBLIC_ADDRESS]})
        EgressPolicy(resolver=resolver).resolve("https://example.com/a")
        assert resolver.asked == [("example.com", 443)]


class TestTheValidatedUrl:
    """The address the policy chose is the address the fetcher connects to."""

    def test_the_request_target_is_the_path_and_the_query(self):
        resolved = policy_for([PUBLIC_ADDRESS]).resolve("https://example.com/a/b?x=1&y=2")
        assert resolved.request_target == "/a/b?x=1&y=2"

    def test_a_bare_host_asks_for_the_root(self):
        assert policy_for([PUBLIC_ADDRESS]).resolve("https://example.com").request_target == "/"

    def test_the_host_header_leaves_out_the_default_port(self):
        resolved = policy_for([PUBLIC_ADDRESS]).resolve("https://example.com/")
        assert resolved.host_header == "example.com"

    def test_the_host_header_carries_a_port_that_is_not_the_default(self):
        resolved = policy_for([PUBLIC_ADDRESS]).resolve("https://example.com:8443/")
        assert resolved.host_header == "example.com:8443"
        assert resolved.port == 8443

    def test_every_address_is_reported(self):
        resolved = policy_for([PUBLIC_ADDRESS, PUBLIC_ADDRESS_V6]).resolve("http://example.com/")
        assert resolved.addresses == (PUBLIC_ADDRESS, PUBLIC_ADDRESS_V6)
        assert resolved.address == PUBLIC_ADDRESS
        assert isinstance(resolved, ValidatedUrl)


class TestTheContentType:
    """A page is HTML; a PDF is a thing the model has to be told about."""

    @pytest.mark.parametrize("media_type", ["text/html", "application/xhtml+xml", "TEXT/HTML"])
    def test_a_page_is_read(self, media_type):
        policy_for([PUBLIC_ADDRESS]).check_content_type(media_type)

    @pytest.mark.parametrize("media_type", ["application/pdf", "image/png", "text/plain"])
    def test_something_that_is_not_a_page_is_refused_and_named(self, media_type):
        with pytest.raises(NonHtmlContent) as refusal:
            policy_for([PUBLIC_ADDRESS]).check_content_type(media_type)
        assert media_type in str(refusal.value)

    def test_no_content_type_at_all_is_refused(self):
        with pytest.raises(NonHtmlContent) as refusal:
            policy_for([PUBLIC_ADDRESS]).check_content_type("")
        assert "declared no content type" in str(refusal.value)


class TestTheCaps:
    """A body has a ceiling, before and after decompression."""

    def test_a_body_at_the_cap_is_read(self):
        policy_for([PUBLIC_ADDRESS], max_wire_bytes=100).check_wire_size(100)

    def test_a_body_over_the_cap_is_refused_with_both_numbers(self):
        with pytest.raises(TooLarge) as refusal:
            policy_for([PUBLIC_ADDRESS], max_wire_bytes=100).check_wire_size(101)
        assert "100" in str(refusal.value) and "101" in str(refusal.value)

    def test_the_decompressed_cap_is_its_own(self):
        policy = policy_for([PUBLIC_ADDRESS], max_wire_bytes=100, max_decompressed_bytes=1000)
        policy.check_decompressed_size(1000)
        with pytest.raises(TooLarge):
            policy.check_decompressed_size(1001)


class TestTheRedirectChain:
    """A chain is capped, and a hop that repeats is a loop."""

    def test_a_chain_within_the_cap_is_followed(self):
        policy = policy_for([PUBLIC_ADDRESS], max_redirects=3)
        for taken in range(3):
            policy.check_redirects([f"https://example.com/{n}" for n in range(taken)], "https://example.com/next")

    def test_a_chain_past_the_cap_is_refused(self):
        policy = policy_for([PUBLIC_ADDRESS], max_redirects=2)
        chain = ["https://example.com/1", "https://example.com/2", "https://example.com/3"]
        with pytest.raises(RedirectLoop) as refusal:
            policy.check_redirects(chain, "https://example.com/4")
        assert "longer than 2" in str(refusal.value)

    def test_a_hop_that_repeats_is_a_loop(self):
        with pytest.raises(RedirectLoop) as refusal:
            policy_for([PUBLIC_ADDRESS]).check_redirects(
                ["https://example.com/1", "https://example.com/2"], "https://example.com/1"
            )
        assert "repeats" in str(refusal.value)

    def test_the_default_cap_is_the_proposed_one(self):
        assert DEFAULT_MAX_REDIRECTS == 5


class TestThePolicyItself:
    """The policy is built once, validated once, and shared."""

    def test_a_policy_without_a_scheme_is_a_mistake(self):
        with pytest.raises(ValueError):
            EgressPolicy(allowed_schemes=[])

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"max_redirects": -1},
            {"max_wire_bytes": -1},
            {"max_decompressed_bytes": -1},
            {"max_targets": -1},
            {"timeout": 0},
        ],
    )
    def test_a_negative_cap_is_a_mistake(self, kwargs):
        with pytest.raises(ValueError):
            EgressPolicy(**kwargs)

    def test_the_schemes_are_lowercased(self):
        assert EgressPolicy(allowed_schemes=["HTTP"]).allowed_schemes == ("http",)
