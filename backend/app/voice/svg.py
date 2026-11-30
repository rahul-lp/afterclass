"""Validate Luna's SVG as a small, standalone illustration."""
import math
import re
from xml.etree import ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)
ELEMENTS = {
    "svg", "g", "defs", "title", "desc", "path", "rect", "circle", "ellipse", "line",
    "polyline", "polygon", "text", "tspan", "marker", "linearGradient", "radialGradient", "stop",
}
ATTRIBUTES = {
    "id", "role", "aria-label", "aria-labelledby", "aria-describedby",
    "viewBox", "preserveAspectRatio", "width", "height", "x", "y", "x1", "x2", "y1", "y2", "rx", "ry", "r",
    "cx", "cy", "fx", "fy", "d", "points", "transform", "fill", "stroke", "stroke-width",
    "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "stroke-opacity", "fill-opacity",
    "fill-rule", "opacity", "text-anchor", "font-family", "font-size", "font-weight", "dy", "dx",
    "markerWidth", "markerHeight", "markerUnits", "refX", "refY", "orient", "marker-start",
    "marker-mid", "marker-end", "gradientTransform", "gradientUnits", "offset", "stop-color", "stop-opacity",
}
REFERENCE = re.compile(r"url\(#[A-Za-z_][\w.-]*\)")
PAINT = re.compile(r"(?:#[0-9a-fA-F]{3,8}|[a-zA-Z]+|rgba?\([0-9.,%\s]+\))")


def static_svg(markup: str) -> str | None:
    return inspect_svg(markup)[0]


def inspect_svg(markup: str) -> tuple[str | None, dict[str, str | int]]:
    size = len(markup.encode())
    if size > 12_000:
        return None, {"reason": "svg_too_large", "svg_bytes": size}
    if "<!" in markup or "<?" in markup:
        return None, {"reason": "svg_xml_directive"}
    try:
        root = ET.fromstring(markup)
    except ET.ParseError as exc:
        line, column = exc.position
        return None, {"reason": "svg_malformed_xml", "svg_line": line, "svg_column": column,
                      "svg_xml_code": exc.code}
    if root.tag not in ("svg", f"{{{SVG}}}svg"):
        return None, {"reason": "svg_invalid_root"}
    if "viewBox" not in root.attrib:
        return None, {"reason": "svg_missing_viewbox"}
    try:
        dimensions = [float(value) for value in re.split(r"[\s,]+", root.attrib["viewBox"].strip())]
    except ValueError:
        return None, {"reason": "svg_invalid_viewbox"}
    if len(dimensions) != 4 or not all(math.isfinite(value) for value in dimensions) or min(dimensions[2:]) <= 0:
        return None, {"reason": "svg_invalid_viewbox"}
    for count, element in enumerate(root.iter(), 1):
        prefix, _, tag = element.tag.rpartition("}")
        if count > 140:
            return None, {"reason": "svg_too_many_elements"}
        if prefix not in ("", f"{{{SVG}"):
            return None, {"reason": "svg_unsupported_namespace", "svg_element": tag}
        if tag not in ELEMENTS:
            return None, {"reason": "svg_unsupported_element", "svg_element": tag}
        element.tag = f"{{{SVG}}}{tag}"
        for attribute, value in element.attrib.items():
            location = {"svg_element": tag, "svg_attribute": attribute.rpartition("}")[2]}
            if attribute not in ATTRIBUTES:
                return None, {"reason": "svg_unsupported_attribute", **location}
            if len(value) > 4096:
                return None, {"reason": "svg_attribute_too_long", **location}
            if attribute.startswith("marker-") or attribute in ("fill", "stroke", "stop-color"):
                if not (PAINT.fullmatch(value) or REFERENCE.fullmatch(value)):
                    return None, {"reason": "svg_unsupported_paint", **location}
    return ET.tostring(root, encoding="unicode"), {}
