# Layout Preview: the power of a heat source in its label and in the legend, with an SI prefix.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from setupEM.layout_preview import format_power  # noqa: E402


def test_power_with_prefix():
    assert format_power(0.00595186) == "5.95 mW"
    assert format_power(8.25256e-05) == "82.5 µW"
    assert format_power(2.94632e-07) == "295 nW"
    assert format_power(0.031) == "31 mW"
    assert format_power(1) == "1 W"
    assert format_power(1500) == "1.5 kW"
    assert format_power("0.01") == "10 mW", "the thermal tab's values can be text"


def test_power_edges():
    assert format_power(0) == "0 W"
    assert format_power(0.9996) == "1 W", "not '1e+03 mW'"
    assert format_power(0.99949) == "999 mW"
    assert format_power(-0.002) == "-2 mW"
    assert format_power(1e-14) == "0.01 pW", "below the smallest prefix"
