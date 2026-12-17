#!/usr/bin/python3
import argparse
import copy
import json
import math
import os
import re
import subprocess
import sys
from collections import defaultdict, deque
from dataclasses import dataclass
from enum import Enum
from tempfile import TemporaryDirectory
from typing import (
    DefaultDict,
    Deque,
    Dict,
    List,
    Optional,
    Set,
    Tuple,
    TypedDict,
    Union,
)

from lxml import etree


class SymbolType(Enum):
    BEGIN = 0
    END = 1
    NONE = 2


@dataclass(frozen=True)
class Symbol:
    allowed: bool
    type: SymbolType
    sibling: Optional[str]


SYMBOLS: Dict[str, Symbol] = {
    ".": Symbol(True, SymbolType.NONE, None),
    "-": Symbol(False, SymbolType.NONE, None),
    "(": Symbol(True, SymbolType.BEGIN, ")"),
    ")": Symbol(True, SymbolType.END, "("),
    "[": Symbol(False, SymbolType.BEGIN, "]"),
    "]": Symbol(False, SymbolType.END, "["),
    "{": Symbol(False, SymbolType.BEGIN, "}"),
    "}": Symbol(False, SymbolType.END, "{"),
    "<": Symbol(False, SymbolType.BEGIN, ">"),
    ">": Symbol(False, SymbolType.END, "<"),
    "A": Symbol(False, SymbolType.BEGIN, "a"),
    "a": Symbol(False, SymbolType.END, "A"),
    "B": Symbol(False, SymbolType.BEGIN, "b"),
    "b": Symbol(False, SymbolType.END, "B"),
    "C": Symbol(False, SymbolType.BEGIN, "c"),
    "c": Symbol(False, SymbolType.END, "C"),
    "D": Symbol(False, SymbolType.BEGIN, "d"),
    "d": Symbol(False, SymbolType.END, "D"),
    "E": Symbol(False, SymbolType.BEGIN, "e"),
    "e": Symbol(False, SymbolType.END, "E"),
}

COLORS: Dict[str, str] = {
    "]": "0.18 0.439 0.071",
    "}": "0.059 0.125 0.373",
    ">": "0.514 0.075 0",
    "a": "0.333 0.043 0.357",
    "b": "0.29 0.447 0.616",
    "c": "0.545 0.463 0.02",
    "d": "0.773 0.396 0.812",
    "e": "0.624 0.725 0.145",
    "NOT_REPRESENTED": "#6b7280",
    "-": "1 0 0",
}

CSS_COLOR_NAMES: Dict[str, str] = {
    "black": "#000000",
    "blue": "#0000ff",
    "cyan": "#00ffff",
    "gray": "#808080",
    "green": "#008000",
    "grey": "#808080",
    "magenta": "#ff00ff",
    "orange": "#ffa500",
    "purple": "#800080",
    "red": "#ff0000",
    "white": "#ffffff",
    "yellow": "#ffff00",
}

SVG_NS = "http://www.w3.org/2000/svg"
OUTPUT_SVG = "rna.svg"
MAX_STRUCTURE_LENGTH = 32767
NUCLEOTIDE_RADIUS = 8.0
SYMBOL_RADIUS = NUCLEOTIDE_RADIUS * 0.5
INNER_SCALE = 0.45
CANONICAL_BP_COLOR = "#c0c0c0"
CIRCLE_FILL = "#f7f7f7"
CIRCLE_STROKE = "#777777"
CIRCLE_STROKE_WIDTH = "1"
MISSING_CIRCLE_STROKE = "#d32f2f"
MISSING_TEXT_FILL = "#d32f2f"
LINE_PADDING = NUCLEOTIDE_RADIUS + float(CIRCLE_STROKE_WIDTH) / 2.0

LW_EDGE_MAP = {"W": "W", "H": "H", "S": "S"}
BP_STYLES = {"simple", "lw", "lw_alt"}
STACKING_PLACEMENTS = {
    "centered",
    "first-partner",
    "second-partner",
    "both-partners",
    "opposing-partners",
}

DEFAULT_NUM_PERIOD = 10
NUMBER_TICK_LENGTH = 5.0
NUMBER_GAP = 4.0
NUMBER_FONT_SIZE = "7"
NUMBER_FONT_WEIGHT = "bold"
NUMBER_COLOR = "#555555"


class StrandInput(TypedDict):
    name: str
    sequence: str
    structure: str


class InteractionInput(TypedDict):
    i: int
    j: int
    lw: Optional[str]
    color: Optional[str]
    style: Optional[str]


class StackingInput(TypedDict):
    i: int
    j: int
    color: Optional[str]
    thickness: Optional[Union[int, float, str]]


class PuzzlerInput(TypedDict):
    strands: List[StrandInput]
    interactions: Optional[List[InteractionInput]]
    stackings: Optional[List[StackingInput]]
    nucleotide_colors: Optional[Dict[str, str]]
    num_labels: Optional[Dict[str, str]]
    num_period: Optional[int]
    bp_style: Optional[str]
    stacking_arrow_placement: Optional[str]
    stacking_arrow_gap: Optional[float]
    draw_backbone: Optional[bool]
    theme: Optional[str]
    debug: Optional[bool]


@dataclass(frozen=True)
class ThemeSpec:
    name: str
    backbone_color: str
    backbone_width: float  # local RNAplot coordinate units
    draw_circles: bool
    circle_fill: str
    circle_stroke: str
    circle_stroke_width: float  # local units
    show_nucleotide_labels: bool
    nucleotide_text_color: str
    nucleotide_font_size: float  # local units
    nucleotide_text_weight: str = "400"
    nucleotide_text_halo_color: Optional[str] = None
    nucleotide_text_halo_width: float = 0.0  # local units
    canonical_bp_color: str = "#c0c0c0"
    basepair_width: float = 1.2  # local units
    interaction_width: float = 1.3  # local units for stroke_width == 2
    grayscale_data_colors: bool = False
    apply_nucleotide_colors_to_circles: bool = True
    apply_nucleotide_colors_to_backbone: bool = False
    default_num_period: int = 0
    number_color: str = "#555555"
    number_stroke_width: float = 0.7  # local units


THEMES: Dict[str, ThemeSpec] = {
    "classic": ThemeSpec(
        name="classic",
        backbone_color="#8a8a8a",
        backbone_width=1.4,
        draw_circles=True,
        circle_fill="#ffffff",
        circle_stroke="#8b95a1",
        circle_stroke_width=0.75,
        show_nucleotide_labels=True,
        nucleotide_text_color="#172026",
        nucleotide_font_size=10.5,
        canonical_bp_color="#c0c0c0",
        basepair_width=1.2,
        interaction_width=1.3,
        grayscale_data_colors=False,
        apply_nucleotide_colors_to_circles=True,
        apply_nucleotide_colors_to_backbone=False,
        default_num_period=0,
        number_color="#555555",
    ),
    "halo": ThemeSpec(
        name="halo",
        backbone_color="#5f6b73",
        backbone_width=1.4,
        draw_circles=False,
        circle_fill="#ffffff",
        circle_stroke="#777777",
        circle_stroke_width=0.75,
        show_nucleotide_labels=True,
        nucleotide_text_color="#172026",
        nucleotide_font_size=11.0,
        nucleotide_text_weight="500",
        nucleotide_text_halo_color="#ffffff",
        nucleotide_text_halo_width=3.2,
        canonical_bp_color="#9aa3aa",
        basepair_width=1.2,
        interaction_width=1.3,
        grayscale_data_colors=False,
        apply_nucleotide_colors_to_circles=False,
        apply_nucleotide_colors_to_backbone=False,
        default_num_period=0,
        number_color="#555555",
    ),
    "minimal": ThemeSpec(
        name="minimal",
        backbone_color="#5f6b73",
        backbone_width=1.4,
        draw_circles=False,
        circle_fill="#ffffff",
        circle_stroke="#777777",
        circle_stroke_width=0.75,
        show_nucleotide_labels=False,
        nucleotide_text_color="#333333",
        nucleotide_font_size=11.0,
        canonical_bp_color="#9aa3aa",
        basepair_width=1.2,
        interaction_width=1.3,
        grayscale_data_colors=False,
        apply_nucleotide_colors_to_circles=False,
        apply_nucleotide_colors_to_backbone=True,
        default_num_period=0,
        number_color="#555555",
    ),
    "mono": ThemeSpec(
        name="mono",
        backbone_color="#3f4750",
        backbone_width=1.2,
        draw_circles=True,
        circle_fill="#ffffff",
        circle_stroke="#4b5563",
        circle_stroke_width=0.65,
        show_nucleotide_labels=True,
        nucleotide_text_color="#111827",
        nucleotide_font_size=11.0,
        canonical_bp_color="#667085",
        basepair_width=1.0,
        interaction_width=1.1,
        grayscale_data_colors=True,
        apply_nucleotide_colors_to_circles=True,
        apply_nucleotide_colors_to_backbone=False,
        default_num_period=0,
        number_color="#333333",
    ),
}
DEFAULT_THEME = "classic"
SVG_OUTPUT_SCALE = 3.0


@dataclass(frozen=True)
class PuzzlerInteraction:
    number_left: int
    number_right: int
    color: str
    stroke_width: str = "2"
    dasharray: Optional[str] = None
    dashoffset: Optional[str] = None
    lw: Optional[str] = None
    edge5: Optional[str] = None
    edge3: Optional[str] = None
    cis: bool = True
    style: str = "lw"
    is_canonical: bool = False


@dataclass(frozen=True)
class PuzzlerStacking:
    number_left: int
    number_right: int
    color: str
    stroke_width: str = "2.5"
    arrow_placement: str = "centered"
    arrow_gap: Optional[float] = None


@dataclass
class SymbolPlacement:
    """An LW symbol (or rigid pair of symbols) placed on a bond."""

    style: str  # "single", "pair", "alt"
    center: Tuple[float, float]
    ux: float
    uy: float
    angle: float
    edge5: str
    edge3: str
    cis: bool
    color: str
    stroke_width: str
    symbol_radius: float
    pair_offset: float = 0.0


def color_to_svg(color_str: str) -> str:
    color_str = color_str.strip()
    if not color_str:
        return "rgb(128,128,128)"
    lower = color_str.lower()
    if lower in CSS_COLOR_NAMES:
        return CSS_COLOR_NAMES[lower]
    if color_str.startswith("#"):
        return color_str
    if color_str.startswith("rgb("):
        return color_str
    if "," in color_str:
        parts = [part.strip() for part in color_str.split(",")]
        if len(parts) == 3:
            return f"rgb({int(parts[0])},{int(parts[1])},{int(parts[2])})"
    parts = color_str.split()
    if len(parts) != 3:
        raise ValueError(f"Unsupported color format: {color_str}")
    r = int(round(float(parts[0]) * 255))
    g = int(round(float(parts[1]) * 255))
    b = int(round(float(parts[2]) * 255))
    return f"rgb({r},{g},{b})"


def _parse_svg_rgb(color: str) -> Optional[Tuple[int, int, int]]:
    value = color.strip()
    if value.startswith("#"):
        hex_value = value[1:]
        if len(hex_value) == 3:
            hex_value = "".join(ch * 2 for ch in hex_value)
        if len(hex_value) == 6:
            try:
                return (
                    int(hex_value[0:2], 16),
                    int(hex_value[2:4], 16),
                    int(hex_value[4:6], 16),
                )
            except ValueError:
                return None
    if value.startswith("rgb(") and value.endswith(")"):
        parts = [part.strip() for part in value[4:-1].split(",")]
        if len(parts) == 3:
            try:
                return tuple(max(0, min(255, int(round(float(p))))) for p in parts)  # type: ignore[return-value]
            except ValueError:
                return None
    return None


def theme_color(color_str: str, theme: ThemeSpec) -> str:
    svg_color = color_to_svg(color_str)
    if not theme.grayscale_data_colors:
        return svg_color
    rgb = _parse_svg_rgb(svg_color)
    if rgb is None:
        return svg_color
    r, g, b = rgb
    luminance = 0.299 * r + 0.587 * g + 0.114 * b
    gray = int(round(40 + (luminance / 255.0) * 120))
    return f"#{gray:02x}{gray:02x}{gray:02x}"


def _linear_channel(value: int) -> float:
    channel = value / 255.0
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def _relative_luminance(rgb: Tuple[int, int, int]) -> float:
    r, g, b = rgb
    return (
        0.2126 * _linear_channel(r)
        + 0.7152 * _linear_channel(g)
        + 0.0722 * _linear_channel(b)
    )


def _contrast_ratio(rgb1: Tuple[int, int, int], rgb2: Tuple[int, int, int]) -> float:
    l1 = _relative_luminance(rgb1)
    l2 = _relative_luminance(rgb2)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def readable_text_fill(
    fill_color: str,
    dark_text: str,
    light_text: str = "#ffffff",
) -> str:
    """Pick whichever of dark/light text has better contrast on fill_color."""
    fill_rgb = _parse_svg_rgb(fill_color)
    dark_rgb = _parse_svg_rgb(dark_text)
    light_rgb = _parse_svg_rgb(light_text)
    if fill_rgb is None or dark_rgb is None or light_rgb is None:
        return dark_text
    if _contrast_ratio(fill_rgb, light_rgb) > _contrast_ratio(fill_rgb, dark_rgb):
        return light_text
    return dark_text


def parse_lw(lw: str) -> Optional[Tuple[bool, str, str]]:
    """Parse a Leontis–Westhof string (e.g. 'cWW', 'tWH') into (cis, edge5, edge3)."""
    if not lw or len(lw) != 3:
        return None
    s = lw.upper()
    if s[0] == "C":
        cis = True
    elif s[0] == "T":
        cis = False
    else:
        return None
    edge5 = LW_EDGE_MAP.get(s[1])
    edge3 = LW_EDGE_MAP.get(s[2])
    if edge5 is None or edge3 is None:
        return None
    return cis, edge5, edge3


def load_and_validate_json(file_path: str) -> PuzzlerInput:
    try:
        with open(file_path, "r") as f:
            data: PuzzlerInput = json.load(f)
    except FileNotFoundError:
        print(f"Error: File not found at {file_path}", file=sys.stderr)
        raise
    except json.JSONDecodeError:
        print(f"Error: Could not decode JSON from {file_path}", file=sys.stderr)
        raise

    if "strands" not in data or not isinstance(data["strands"], list):
        raise ValueError("Missing or invalid 'strands' in JSON data.")
    if not data["strands"]:
        raise ValueError("'strands' list must not be empty.")

    for idx, strand in enumerate(data["strands"]):
        if not isinstance(strand, dict):
            raise ValueError(f"Strand at index {idx} must be an object.")
        for field in ("name", "sequence", "structure"):
            if field not in strand or not isinstance(strand[field], str):
                raise ValueError(f"Strand at index {idx} missing or invalid '{field}'.")
        if len(strand["sequence"]) != len(strand["structure"]):
            raise ValueError(
                f"Strand '{strand['name']}': sequence length ({len(strand['sequence'])}) "
                f"!= structure length ({len(strand['structure'])})"
            )

    if "interactions" in data and data["interactions"] is not None:
        if not isinstance(data["interactions"], list):
            raise ValueError("'interactions' must be a list.")
        for idx, interaction in enumerate(data["interactions"]):
            if not isinstance(interaction, dict):
                raise ValueError(f"Interaction at index {idx} must be an object.")
            for field in ("i", "j"):
                if field not in interaction or not isinstance(interaction[field], int):
                    raise ValueError(
                        f"Interaction at index {idx} missing or invalid '{field}'."
                    )
                if interaction[field] <= 0:
                    raise ValueError(
                        f"Interaction at index {idx} has non-positive '{field}': {interaction[field]}"
                    )

    if "stackings" in data and data["stackings"] is not None:
        if not isinstance(data["stackings"], list):
            raise ValueError("'stackings' must be a list.")
        for idx, stacking in enumerate(data["stackings"]):
            if not isinstance(stacking, dict):
                raise ValueError(f"Stacking at index {idx} must be an object.")
            for field in ("i", "j"):
                if field not in stacking or not isinstance(stacking[field], int):
                    raise ValueError(
                        f"Stacking at index {idx} missing or invalid '{field}'."
                    )
                if stacking[field] <= 0:
                    raise ValueError(
                        f"Stacking at index {idx} has non-positive '{field}': {stacking[field]}"
                    )

    if data.get("bp_style") is not None and data["bp_style"].lower() not in BP_STYLES:
        raise ValueError(
            f"Invalid bp_style '{data['bp_style']}'. Allowed: {sorted(BP_STYLES)}."
        )

    if data.get("stacking_arrow_placement") is not None:
        placement = data["stacking_arrow_placement"].lower()
        if placement not in STACKING_PLACEMENTS:
            raise ValueError(
                f"Invalid stacking_arrow_placement '{data['stacking_arrow_placement']}'. "
                f"Allowed: {sorted(STACKING_PLACEMENTS)}."
            )

    if data.get("draw_backbone") is not None and not isinstance(
        data["draw_backbone"], bool
    ):
        raise ValueError("'draw_backbone' must be a boolean.")

    if data.get("theme") is not None:
        if not isinstance(data["theme"], str) or data["theme"].lower() not in THEMES:
            raise ValueError(
                f"Invalid theme '{data['theme']}'. Allowed: {sorted(THEMES)}."
            )

    if data.get("num_period") is not None:
        if not isinstance(data["num_period"], int) or data["num_period"] < 0:
            raise ValueError("'num_period' must be a non-negative integer.")

    if data.get("debug") is not None and not isinstance(data["debug"], bool):
        raise ValueError("'debug' must be a boolean.")

    return data


def preprocess(
    data: PuzzlerInput,
) -> Tuple[
    str,
    str,
    List[PuzzlerInteraction],
    List[PuzzlerStacking],
    List[int],
    Set[int],
    List[int],
]:
    orig_lengths = [len(s["sequence"]) for s in data["strands"]]

    # --- detect strands without canonical base pairs (no '(' or ')') ---
    needs_wrap = [
        i
        for i, strand in enumerate(data["strands"])
        if "(" not in strand["structure"] and ")" not in strand["structure"]
    ]

    # --- build sequence/structure with wrapping + inter-strand phantoms ---
    seq_parts: List[str] = []
    struct_parts: List[str] = []
    phantom_positions: Set[int] = set()
    orig_to_new: List[int] = [0] * sum(orig_lengths)
    new_pos = 1
    orig_pos = 1

    for i, (seq, struct) in enumerate(
        zip(
            (s["sequence"] for s in data["strands"]),
            (s["structure"] for s in data["strands"]),
        )
    ):
        wrap = i in needs_wrap
        if wrap:
            seq_parts.append("N")
            struct_parts.append("(")
            phantom_positions.add(new_pos)
            new_pos += 1

        for ch in seq:
            orig_to_new[orig_pos - 1] = new_pos
            seq_parts.append(ch)
            orig_pos += 1
            new_pos += 1

        for ch in struct:
            struct_parts.append(ch)

        if wrap:
            seq_parts.append("N")
            struct_parts.append(")")
            phantom_positions.add(new_pos)
            new_pos += 1

        if i < len(orig_lengths) - 1:
            phantom_positions.add(new_pos)
            seq_parts.append("N")
            struct_parts.append(".")
            new_pos += 1

    sequence = "".join(seq_parts)
    structure_raw = "".join(struct_parts)

    bp_style = (data.get("bp_style") or "lw").lower()
    if bp_style not in BP_STYLES:
        bp_style = "lw"

    canonical_interactions: List[PuzzlerInteraction] = []
    custom_interactions: List[PuzzlerInteraction] = []
    stackings: List[PuzzlerStacking] = []
    missing_res_numbers: List[int] = []
    modified_structure_chars: List[str] = []
    residue_stack: DefaultDict[str, Deque[int]] = defaultdict(deque)

    for i, char in enumerate(structure_raw):
        symbol = SYMBOLS.get(char)
        if symbol is None:
            raise ValueError(f"Unknown structure symbol '{char}' at position {i + 1}")
        # Inter-strand phantoms have '.' structure; wrapping phantoms have
        # '(' or ')' which must survive into modified_structure so that
        # RNAplot draws a circle.  The phantom base pair is filtered from
        # canonical_interactions below.
        if symbol.allowed:
            modified_structure_chars.append(char)
            if char == "(":
                residue_stack[char].append(i + 1)
            elif char == ")":
                if not residue_stack[symbol.sibling]:  # type: ignore[arg-type]
                    raise ValueError(
                        f"Unmatched closing symbol '{char}' at position {i + 1}"
                    )
                left = residue_stack[symbol.sibling].pop()  # type: ignore[arg-type]
                right = i + 1
                # Skip phantom base pairs (both ends are phantoms)
                if left in phantom_positions and right in phantom_positions:
                    continue
                canonical_interactions.append(
                    PuzzlerInteraction(
                        left,
                        right,
                        "rgb(0,0,0)",
                        is_canonical=True,
                    )
                )
        else:
            modified_structure_chars.append(".")
            if char == "-":
                missing_res_numbers.append(i + 1)
            else:
                if symbol.type == SymbolType.BEGIN:
                    residue_stack[char].append(i + 1)
                else:
                    if not residue_stack[symbol.sibling]:  # type: ignore
                        raise ValueError(
                            f"Unmatched closing symbol '{char}' at position {i + 1}"
                        )
                    custom_interactions.append(
                        PuzzlerInteraction(
                            residue_stack[symbol.sibling].pop(),  # type: ignore
                            i + 1,
                            COLORS[char],
                            style="simple",
                        )
                    )

    modified_structure = "".join(modified_structure_chars)

    extra_interactions = data.get("interactions")
    if extra_interactions:
        for interaction in extra_interactions:
            color = interaction.get("color") or COLORS["NOT_REPRESENTED"]
            style = (interaction.get("style") or bp_style).lower()
            if style not in BP_STYLES:
                style = bp_style
            lw = interaction.get("lw")
            parsed = parse_lw(lw) if lw else None
            if parsed is None:
                style = "simple"
            custom_interactions.append(
                PuzzlerInteraction(
                    orig_to_new[interaction["i"] - 1],
                    orig_to_new[interaction["j"] - 1],
                    color,
                    lw=lw,
                    edge5=parsed[1] if parsed else None,
                    edge3=parsed[2] if parsed else None,
                    cis=parsed[0] if parsed else True,
                    style=style,
                )
            )

    extra_stackings = data.get("stackings")
    if extra_stackings:
        placement = (data.get("stacking_arrow_placement") or "centered").lower()
        if placement not in STACKING_PLACEMENTS:
            placement = "centered"
        gap = data.get("stacking_arrow_gap")
        for stacking in extra_stackings:
            color = stacking.get("color") or "#4a90e2"
            thickness = str(stacking.get("thickness", "2.5"))
            stackings.append(
                PuzzlerStacking(
                    orig_to_new[stacking["i"] - 1],
                    orig_to_new[stacking["j"] - 1],
                    color,
                    stroke_width=thickness,
                    arrow_placement=placement,
                    arrow_gap=gap,
                )
            )

    for symbol, stack in residue_stack.items():
        if stack:
            raise ValueError(f"Unmatched opening symbol '{symbol}' in structure")

    custom_pairs = {
        tuple(sorted((interaction.number_left, interaction.number_right)))
        for interaction in custom_interactions
    }
    interactions = [
        interaction
        for interaction in canonical_interactions
        if tuple(sorted((interaction.number_left, interaction.number_right)))
        not in custom_pairs
    ]
    interactions.extend(custom_interactions)

    return (
        sequence,
        modified_structure,
        interactions,
        stackings,
        missing_res_numbers,
        phantom_positions,
        orig_to_new,
    )


def generate_rnapuzzler_svg(sequence: str, structure: str) -> str:
    seq_len = len(sequence)
    if seq_len > MAX_STRUCTURE_LENGTH:
        raise RuntimeError(
            f"Maximum structure length ({MAX_STRUCTURE_LENGTH}) for RNApuzzler exceeded"
        )

    with TemporaryDirectory() as directory:
        subprocess.run(
            ["RNAplot", "-t", "4", "--output-format=svg"],
            input=f">rna\n{sequence}\n{structure}\n",
            capture_output=True,
            cwd=directory,
            text=True,
            check=True,
        )

        svg_candidates = [
            os.path.join(directory, filename)
            for filename in os.listdir(directory)
            if filename.endswith(".svg")
        ]

        if not svg_candidates:
            raise RuntimeError("RNApuzzler SVG was not created!")

        with open(svg_candidates[0], "r", encoding="utf-8") as f:
            svg_content = f.read()

        if "<svg" not in svg_content:
            raise RuntimeError("RNApuzzler output is not a valid SVG!")

    return svg_content


def extract_nucleotide_coords(
    root: etree._Element,
) -> List[Tuple[float, float]]:
    coords: List[Tuple[float, float]] = []
    seq_group = find_seq_group_by_text(root)
    if seq_group is None:
        return coords

    for text_elem in seq_group.findall(f"{{{SVG_NS}}}text"):
        x = float(text_elem.get("x", "0"))
        y = float(text_elem.get("y", "0"))
        coords.append((x, y))

    if not coords:
        for text_elem in seq_group.findall("text"):
            x = float(text_elem.get("x", "0"))
            y = float(text_elem.get("y", "0"))
            coords.append((x, y))

    return coords


def find_seq_group_by_text(root: etree._Element) -> Optional[etree._Element]:
    g = root.find(f".//{{{SVG_NS}}}g[@id='seq']")
    if g is None:
        g = root.find(".//g[@id='seq']")
    if g is not None:
        return g

    for g in root.iter(f"{{{SVG_NS}}}g"):
        if g.get("font-family") and g.findall(f"{{{SVG_NS}}}text"):
            return g
    for g in root.iter("g"):
        if g.get("font-family") and g.findall("text"):
            return g

    return None


def find_main_group(root: etree._Element) -> Optional[etree._Element]:
    for child in root:
        if child.tag == f"{{{SVG_NS}}}g" or child.tag == "g":
            if child.get("transform"):
                return child
    return None


def get_main_group_scale(main_group: Optional[etree._Element]) -> float:
    """Return the average uniform scale factor applied by RNAplot's root <g>."""
    if main_group is None:
        return 1.0
    transform = main_group.get("transform") or ""
    match = re.search(r"scale\(([^)]+)\)", transform)
    if not match:
        return 1.0
    parts = [p for p in re.split(r"[,\s]+", match.group(1).strip()) if p]
    if not parts:
        return 1.0
    try:
        sx = float(parts[0])
        sy = float(parts[1]) if len(parts) > 1 else sx
    except ValueError:
        return 1.0
    return (abs(sx) + abs(sy)) / 2.0


def find_seq_group(main_group: etree._Element) -> Optional[etree._Element]:
    for child in main_group:
        tag = child.tag
        if (tag == f"{{{SVG_NS}}}g" or tag == "g") and child.get("id") == "seq":
            return child
    for child in main_group:
        tag = child.tag
        if tag == f"{{{SVG_NS}}}g" or tag == "g":
            if child.get("font-family") and (
                child.findall(f"{{{SVG_NS}}}text") or child.findall("text")
            ):
                return child
    return None


def update_css_styles(root: etree._Element) -> None:
    style_elem = root.find(f".//{{{SVG_NS}}}style")
    if style_elem is None:
        style_elem = root.find(".//style")
    if style_elem is None:
        return

    css = style_elem.text or ""
    css = css.replace("stroke: grey", f"stroke: {CANONICAL_BP_COLOR}")
    css = css.replace("stroke: red", "stroke: black")
    style_elem.text = css


def center_nucleotide_labels(
    seq_group: etree._Element,
    theme: ThemeSpec,
    nucleotide_colors: Optional[Dict[str, str]] = None,
    missing_res_numbers: Optional[List[int]] = None,
    phantom_positions: Optional[Set[int]] = None,
) -> None:
    if seq_group.get("transform"):
        del seq_group.attrib["transform"]
    seq_group.set("text-anchor", "middle")
    seq_group.set("dominant-baseline", "central")
    seq_group.set("fill", theme.nucleotide_text_color)
    seq_group.set("font-family", "sans-serif")
    seq_group.set("font-size", f"{theme.nucleotide_font_size:.3f}")
    seq_group.set("font-weight", theme.nucleotide_text_weight)

    if not theme.show_nucleotide_labels:
        seq_group.set("display", "none")
        return

    missing_set = {str(n) for n in missing_res_numbers or []}
    phantom_set = phantom_positions or set()

    def _style_text(text_elem: etree._Element, pos: str) -> None:
        text_elem.set("font-family", "sans-serif")
        text_elem.set("font-size", f"{theme.nucleotide_font_size:.3f}")
        text_elem.set("font-weight", theme.nucleotide_text_weight)
        text_elem.set("fill", theme.nucleotide_text_color)
        text_elem.set("stroke", "none")
        text_elem.set("stroke-width", "0")
        if int(pos) in phantom_set:
            text_elem.set("display", "none")
            return
        if pos in missing_set:
            text_elem.set("fill", MISSING_TEXT_FILL)
        elif nucleotide_colors and pos in nucleotide_colors:
            svg_color = theme_color(nucleotide_colors[pos], theme)
            if theme.apply_nucleotide_colors_to_circles:
                text_elem.set(
                    "fill",
                    readable_text_fill(svg_color, theme.nucleotide_text_color),
                )
            else:
                text_elem.set("fill", svg_color)

    for i, text_elem in enumerate(seq_group.findall(f"{{{SVG_NS}}}text")):
        _style_text(text_elem, str(i + 1))
    for i, text_elem in enumerate(seq_group.findall("text")):
        _style_text(text_elem, str(i + 1))


def shorten_line(
    x1: float, y1: float, x2: float, y2: float, padding: float = LINE_PADDING
) -> Tuple[float, float, float, float]:
    dx = x2 - x1
    dy = y2 - y1
    length = math.hypot(dx, dy)
    if length == 0:
        return x1, y1, x2, y2

    shrink = min(padding, max((length / 2) - 0.1, 0))
    ux = dx / length
    uy = dy / length
    return (
        x1 + (ux * shrink),
        y1 + (uy * shrink),
        x2 - (ux * shrink),
        y2 - (uy * shrink),
    )


def _points_to_svg(points: List[Tuple[float, float]]) -> str:
    return " ".join(f"{x:.3f},{y:.3f}" for x, y in points)


def _add_circle(
    group: etree._Element,
    cx: float,
    cy: float,
    radius: float,
    fill: str,
    stroke: str,
    stroke_width: str,
) -> None:
    etree.SubElement(
        group,
        f"{{{SVG_NS}}}circle",
        attrib={
            "cx": f"{cx:.3f}",
            "cy": f"{cy:.3f}",
            "r": f"{radius:.3f}",
            "fill": fill,
            "stroke": stroke,
            "stroke-width": stroke_width,
        },
    )


def _add_polygon(
    group: etree._Element,
    points: List[Tuple[float, float]],
    fill: str,
    stroke: str,
    stroke_width: str,
) -> None:
    etree.SubElement(
        group,
        f"{{{SVG_NS}}}polygon",
        attrib={
            "points": _points_to_svg(points),
            "fill": fill,
            "stroke": stroke,
            "stroke-width": stroke_width,
        },
    )


def _symbol_group(
    parent: etree._Element, cx: float, cy: float, angle: float
) -> etree._Element:
    # Translate the shape to (cx,cy) and then rotate it around its own center.
    return etree.SubElement(
        parent,
        f"{{{SVG_NS}}}g",
        attrib={
            "transform": f"translate({cx:.3f},{cy:.3f}) rotate({math.degrees(angle):.3f})"
        },
    )


def _square_points(side: float) -> List[Tuple[float, float]]:
    half = side / 2.0
    return [(-half, -half), (half, -half), (half, half), (-half, half)]


def _triangle_points(side: float) -> List[Tuple[float, float]]:
    """Return an equilateral triangle centered at its centroid, apex along +x."""
    height = (side * math.sqrt(3.0)) / 2.0
    return [
        (-height / 3.0, -side / 2.0),
        (-height / 3.0, side / 2.0),
        (2.0 * height / 3.0, 0.0),
    ]


def _draw_shape(
    group: etree._Element,
    cx: float,
    cy: float,
    angle: float,
    edge: str,
    radius: float,
    fill: str,
    stroke: str,
    stroke_width: str,
) -> None:
    if edge == "W":
        _add_circle(group, cx, cy, radius, fill, stroke, stroke_width)
    elif edge == "H":
        side = math.sqrt(math.pi) * radius
        g = _symbol_group(group, cx, cy, angle)
        _add_polygon(g, _square_points(side), fill, stroke, stroke_width)
    elif edge == "S":
        side = 2.0 * math.sqrt(math.pi / math.sqrt(3.0)) * radius
        g = _symbol_group(group, cx, cy, angle)
        _add_polygon(g, _triangle_points(side), fill, stroke, stroke_width)


def _draw_single_symbol(
    group: etree._Element,
    cx: float,
    cy: float,
    angle: float,
    edge: str,
    radius: float,
    cis: bool,
    color: str,
    stroke_width: str,
) -> None:
    fill = color if cis else "white"
    _draw_shape(group, cx, cy, angle, edge, radius, fill, color, stroke_width)


def _draw_lw_separate(
    group: etree._Element,
    cx: float,
    cy: float,
    ux: float,
    uy: float,
    edge5: str,
    edge3: str,
    cis: bool,
    color: str,
    stroke_width: str,
    dist: float,
    radius: float,
) -> None:
    # Place the two edge symbols on the bond, close to the midpoint.
    # The offset is capped so they do not drift toward the nucleotides on
    # long crossing interactions.
    angle = math.atan2(uy, ux)
    offset = min(radius * 1.6, max((dist / 2.0) - radius, 0.0))
    _draw_single_symbol(
        group,
        cx - ux * offset,
        cy - uy * offset,
        angle,
        edge5,
        radius,
        cis,
        color,
        stroke_width,
    )
    _draw_single_symbol(
        group,
        cx + ux * offset,
        cy + uy * offset,
        angle,
        edge3,
        radius,
        cis,
        color,
        stroke_width,
    )


def _draw_lw_alternative(
    group: etree._Element,
    cx: float,
    cy: float,
    angle: float,
    edge5: str,
    edge3: str,
    cis: bool,
    color: str,
    stroke_width: str,
    radius: float,
) -> None:
    # Outer shape masks the bond line with a white fill + colored outline.
    _draw_shape(group, cx, cy, angle, edge5, radius, "white", color, stroke_width)
    # Inner shape encodes the 3' edge, drawn smaller and nested inside.
    _draw_single_symbol(
        group,
        cx,
        cy,
        angle,
        edge3,
        radius * INNER_SCALE,
        cis,
        color,
        stroke_width,
    )


def _draw_filled_arrowhead(
    group: etree._Element,
    tip: Tuple[float, float],
    ux: float,
    uy: float,
    arrow_len: float,
    color: str,
) -> None:
    """Draw a solid triangular arrowhead.

    The triangle tip is placed at ``tip`` and points along ``(ux, uy)``.
    """
    if arrow_len <= 0.0:
        return
    bx = tip[0] - ux * arrow_len
    by = tip[1] - uy * arrow_len
    nx = -uy
    ny = ux
    half_base = arrow_len * math.tan(math.radians(22.5))
    p1x = bx + nx * half_base
    p1y = by + ny * half_base
    p2x = bx - nx * half_base
    p2y = by - ny * half_base
    points = _points_to_svg([(tip[0], tip[1]), (p1x, p1y), (p2x, p2y)])
    etree.SubElement(
        group,
        f"{{{SVG_NS}}}polygon",
        attrib={
            "points": points,
            "fill": color,
            "stroke": "none",
        },
    )


def _draw_symbol_placement(
    group: etree._Element,
    placement: SymbolPlacement,
) -> None:
    """Render a symbol placement using the existing drawing helpers."""
    cx, cy = placement.center
    angle = placement.angle
    color = placement.color
    stroke_width = placement.stroke_width
    symbol_radius = placement.symbol_radius
    edge5 = placement.edge5
    edge3 = placement.edge3
    cis = placement.cis

    if placement.style == "alt":
        _draw_lw_alternative(
            group, cx, cy, angle, edge5, edge3, cis, color, stroke_width, symbol_radius
        )
    elif placement.style == "pair":
        ux, uy = placement.ux, placement.uy
        offset = placement.pair_offset
        _draw_single_symbol(
            group,
            cx - ux * offset,
            cy - uy * offset,
            angle,
            edge5,
            symbol_radius,
            cis,
            color,
            stroke_width,
        )
        _draw_single_symbol(
            group,
            cx + ux * offset,
            cy + uy * offset,
            angle,
            edge3,
            symbol_radius,
            cis,
            color,
            stroke_width,
        )
    else:
        _draw_single_symbol(
            group, cx, cy, angle, edge5, symbol_radius, cis, color, stroke_width
        )


def class_tokens(element: etree._Element) -> set[str]:
    return set((element.get("class") or "").split())


def remove_rnaplot_base_pair_graphics(main_group: etree._Element) -> None:
    candidates = list(main_group.iterdescendants())
    for element in candidates:
        if "basepairs" not in class_tokens(element):
            continue
        parent = element.getparent()
        if parent is not None:
            parent.remove(element)


def remove_backbone(main_group: etree._Element) -> None:
    """Remove all backbone elements (polyline/path/line) from the SVG."""
    to_remove = []
    for element in main_group.iterdescendants():
        if "backbone" in class_tokens(element):
            to_remove.append(element)
    for element in to_remove:
        parent = element.getparent()
        if parent is not None:
            parent.remove(element)


_SVG_NUMBER_RE = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


def _parse_svg_numbers(value: str) -> List[float]:
    return [float(match.group(0)) for match in _SVG_NUMBER_RE.finditer(value)]


def _map_nucleotide_colors(
    nucleotide_colors: Optional[Dict[str, str]],
    orig_to_new: List[int],
) -> Optional[Dict[str, str]]:
    """Re-key original-position colors onto phantom-inclusive positions."""
    if not nucleotide_colors:
        return nucleotide_colors
    mapped: Dict[str, str] = {}
    for key, color in nucleotide_colors.items():
        try:
            original_pos = int(key)
        except (TypeError, ValueError):
            continue
        if 1 <= original_pos <= len(orig_to_new):
            mapped[str(orig_to_new[original_pos - 1])] = color
    return mapped


def extract_rnaplot_backbone_edges(
    main_group: etree._Element,
    coords: List[Tuple[float, float]],
) -> List[Tuple[int, int, Optional[str]]]:
    """Extract backbone edges from RNAplot's SVG output.

    Returns a list of ``(index_a, index_b, arc_d)`` tuples, where indices are
    0-based positions into ``coords`` and ``arc_d`` is the original SVG path
    command for curved RNApuzzler edges (``None`` for straight segments).
    """
    if not coords:
        return []

    cell_size = 5.0
    grid: Dict[Tuple[int, int], List[int]] = {}
    for idx, (x, y) in enumerate(coords):
        key = (math.floor(x / cell_size), math.floor(y / cell_size))
        grid.setdefault(key, []).append(idx)

    def nearest_index(x: float, y: float) -> Optional[int]:
        gx = math.floor(x / cell_size)
        gy = math.floor(y / cell_size)
        best_idx: Optional[int] = None
        best_dist = float("inf")
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for idx in grid.get((gx + dx, gy + dy), ()):
                    cx, cy = coords[idx]
                    dist = (cx - x) ** 2 + (cy - y) ** 2
                    if dist < best_dist:
                        best_dist = dist
                        best_idx = idx
        if best_idx is not None and best_dist <= 4.0:
            return best_idx
        # Fallback for unexpected coordinate shifts.
        for idx, (cx, cy) in enumerate(coords):
            dist = (cx - x) ** 2 + (cy - y) ** 2
            if dist < best_dist:
                best_dist = dist
                best_idx = idx
        return best_idx if best_dist <= 4.0 else None

    edges: List[Tuple[int, int, Optional[str]]] = []
    for element in main_group.iterdescendants():
        if "backbone" not in class_tokens(element):
            continue
        tag = etree.QName(element).localname
        if tag == "polyline":
            numbers = _parse_svg_numbers(element.get("points") or "")
            points = list(zip(numbers[0::2], numbers[1::2]))
            for (x1, y1), (x2, y2) in zip(points, points[1:]):
                idx_a = nearest_index(x1, y1)
                idx_b = nearest_index(x2, y2)
                if idx_a is not None and idx_b is not None and idx_a != idx_b:
                    edges.append((idx_a, idx_b, None))
        elif tag == "path":
            d = element.get("d") or ""
            numbers = _parse_svg_numbers(d)
            if len(numbers) >= 4:
                x1, y1 = numbers[0], numbers[1]
                x2, y2 = numbers[-2], numbers[-1]
                idx_a = nearest_index(x1, y1)
                idx_b = nearest_index(x2, y2)
                if idx_a is not None and idx_b is not None and idx_a != idx_b:
                    has_arc = "A" in d or "a" in d
                    edges.append((idx_a, idx_b, d if has_arc else None))
        elif tag == "line":
            try:
                x1 = float(element.get("x1") or "0")
                y1 = float(element.get("y1") or "0")
                x2 = float(element.get("x2") or "0")
                y2 = float(element.get("y2") or "0")
            except ValueError:
                continue
            idx_a = nearest_index(x1, y1)
            idx_b = nearest_index(x2, y2)
            if idx_a is not None and idx_b is not None and idx_a != idx_b:
                edges.append((idx_a, idx_b, None))

    return edges


def draw_backbone(
    main_group: etree._Element,
    seq_group: etree._Element,
    coords: List[Tuple[float, float]],
    strands: List[StrandInput],
    phantom_positions: Set[int],
    orig_to_new: List[int],
    theme: ThemeSpec,
    main_scale: float,
    nucleotide_colors: Optional[Dict[str, str]] = None,
    rnaplot_edges: Optional[List[Tuple[int, int, Optional[str]]]] = None,
) -> None:
    """Draw the backbone, preserving RNApuzzler arcs emitted by RNAplot."""
    children = list(main_group)
    try:
        insert_idx = children.index(seq_group)
    except ValueError:
        insert_idx = len(children)

    backbone_group = etree.Element(f"{{{SVG_NS}}}g", attrib={"id": "backbone"})
    local_width = theme.backbone_width
    phantom_set = phantom_positions or set()
    seen_edges: set[Tuple[int, int]] = set()

    def add_edge(ia: int, ib: int, arc_d: Optional[str]) -> None:
        if ia < 0 or ia >= len(coords) or ib < 0 or ib >= len(coords):
            return
        pos_a = ia + 1
        pos_b = ib + 1
        if pos_a in phantom_set or pos_b in phantom_set or ia == ib:
            return
        edge_key = (min(ia, ib), max(ia, ib))
        if edge_key in seen_edges:
            return
        seen_edges.add(edge_key)

        color = theme.backbone_color
        if theme.apply_nucleotide_colors_to_backbone and nucleotide_colors:
            color_key = str(pos_a)
            if color_key not in nucleotide_colors:
                color_key = str(pos_b)
            if color_key in nucleotide_colors:
                color = theme_color(nucleotide_colors[color_key], theme)

        if arc_d is not None:
            path_d = arc_d
        else:
            x1, y1 = coords[ia]
            x2, y2 = coords[ib]
            path_d = f"M {x1:.5f},{y1:.5f} L {x2:.5f},{y2:.5f}"

        etree.SubElement(
            backbone_group,
            f"{{{SVG_NS}}}path",
            attrib={
                "d": path_d,
                "stroke": color,
                "stroke-width": f"{local_width:.4f}",
                "stroke-linecap": "round",
                "stroke-linejoin": "round",
                "fill": "none",
            },
        )

    for ia, ib, arc_d in rnaplot_edges or []:
        add_edge(ia, ib, arc_d)

    # Ensure every consecutive intra-strand pair has a backbone edge, even if
    # RNAplot's output omitted it or used an unexpected format.
    cumulative = 0
    for strand in strands:
        length = len(strand["sequence"])
        for intra in range(1, length):
            pos_a = orig_to_new[cumulative + intra - 1]
            pos_b = orig_to_new[cumulative + intra]
            if pos_a in phantom_set or pos_b in phantom_set:
                continue
            add_edge(pos_a - 1, pos_b - 1, None)
        cumulative += length

    if len(backbone_group) > 0:
        main_group.insert(insert_idx, backbone_group)


def add_interaction_lines(
    main_group: etree._Element,
    seq_group: etree._Element,
    coords: List[Tuple[float, float]],
    interactions: List[PuzzlerInteraction],
    theme: ThemeSpec,
    main_scale: float,
) -> None:
    children = list(main_group)
    try:
        insert_idx = children.index(seq_group)
    except ValueError:
        insert_idx = len(children)

    interactions_group = etree.Element(f"{{{SVG_NS}}}g", attrib={"id": "interactions"})
    symbol_radius = SYMBOL_RADIUS
    padding = LINE_PADDING if theme.draw_circles else 0.0

    placements: List[SymbolPlacement] = []

    for interaction in interactions:
        idx_left = interaction.number_left - 1
        idx_right = interaction.number_right - 1

        if idx_left < 0 or idx_left >= len(coords):
            continue
        if idx_right < 0 or idx_right >= len(coords):
            continue

        x1_orig, y1_orig = coords[idx_left]
        x2_orig, y2_orig = coords[idx_right]
        x1, y1, x2, y2 = shorten_line(
            x1_orig, y1_orig, x2_orig, y2_orig, padding=padding
        )
        svg_color = theme_color(interaction.color, theme)
        symbol_stroke_width = str(max(1.0, float(interaction.stroke_width)))

        if interaction.is_canonical:
            svg_color = theme.canonical_bp_color
            local_line_width = theme.basepair_width
        else:
            try:
                stroke_ratio = max(0.5, float(interaction.stroke_width) / 2.0)
            except ValueError:
                stroke_ratio = 1.0
            local_line_width = theme.interaction_width * stroke_ratio

        line_stroke_width = f"{local_line_width:.4f}"

        line_attrib: Dict[str, str] = {
            "x1": f"{x1:.3f}",
            "y1": f"{y1:.3f}",
            "x2": f"{x2:.3f}",
            "y2": f"{y2:.3f}",
            "stroke": svg_color,
            "fill": "none",
            "stroke-width": line_stroke_width,
            "stroke-linecap": "round",
        }

        if interaction.dasharray:
            line_attrib["stroke-dasharray"] = interaction.dasharray
        if interaction.dashoffset:
            line_attrib["stroke-dashoffset"] = interaction.dashoffset

        etree.SubElement(interactions_group, f"{{{SVG_NS}}}line", attrib=line_attrib)

        edge5 = interaction.edge5
        edge3 = interaction.edge3
        if edge5 is None or edge3 is None or interaction.style == "simple":
            continue

        dx = x2_orig - x1_orig
        dy = y2_orig - y1_orig
        dist = math.hypot(dx, dy)
        if dist == 0:
            continue
        ux = dx / dist
        uy = dy / dist
        cx = (x1_orig + x2_orig) / 2.0
        cy = (y1_orig + y2_orig) / 2.0
        angle = math.atan2(uy, ux)

        if interaction.style == "lw_alt":
            placements.append(
                SymbolPlacement(
                    style="alt",
                    center=(cx, cy),
                    ux=ux,
                    uy=uy,
                    angle=angle,
                    edge5=edge5,
                    edge3=edge3,
                    cis=interaction.cis,
                    color=svg_color,
                    stroke_width=symbol_stroke_width,
                    symbol_radius=symbol_radius,
                )
            )
        elif edge5 == edge3:
            placements.append(
                SymbolPlacement(
                    style="single",
                    center=(cx, cy),
                    ux=ux,
                    uy=uy,
                    angle=angle,
                    edge5=edge5,
                    edge3=edge3,
                    cis=interaction.cis,
                    color=svg_color,
                    stroke_width=symbol_stroke_width,
                    symbol_radius=symbol_radius,
                )
            )
        else:
            offset = min(symbol_radius * 1.6, max((dist / 2.0) - symbol_radius, 0.0))
            placements.append(
                SymbolPlacement(
                    style="pair",
                    center=(cx, cy),
                    ux=ux,
                    uy=uy,
                    angle=angle,
                    edge5=edge5,
                    edge3=edge3,
                    cis=interaction.cis,
                    color=svg_color,
                    stroke_width=symbol_stroke_width,
                    symbol_radius=symbol_radius,
                    pair_offset=offset,
                )
            )

    for placement in placements:
        _draw_symbol_placement(interactions_group, placement)

    main_group.insert(insert_idx, interactions_group)


def add_stacking_markers(
    main_group: etree._Element,
    seq_group: etree._Element,
    coords: List[Tuple[float, float]],
    stackings: List[PuzzlerStacking],
    theme: ThemeSpec,
    main_scale: float,
) -> None:
    if not stackings:
        return

    children = list(main_group)
    try:
        insert_idx = children.index(seq_group)
    except ValueError:
        insert_idx = len(children)

    stackings_group = etree.Element(f"{{{SVG_NS}}}g", attrib={"id": "stackings"})
    padding = LINE_PADDING if theme.draw_circles else 0.0

    for stacking in stackings:
        idx_left = stacking.number_left - 1
        idx_right = stacking.number_right - 1

        if idx_left < 0 or idx_left >= len(coords):
            continue
        if idx_right < 0 or idx_right >= len(coords):
            continue

        x1, y1 = coords[idx_left]
        x2, y2 = coords[idx_right]
        dx = x2 - x1
        dy = y2 - y1
        dist = math.hypot(dx, dy)
        if dist == 0:
            continue
        ux = dx / dist
        uy = dy / dist

        color = theme_color(stacking.color, theme)
        stroke_width = stacking.stroke_width
        try:
            stroke_ratio = max(0.5, float(stroke_width) / 2.5)
        except ValueError:
            stroke_ratio = 1.0
        local_line_width = theme.interaction_width * stroke_ratio
        line_stroke_width = f"{local_line_width:.4f}"

        line_x1, line_y1, line_x2, line_y2 = shorten_line(
            x1, y1, x2, y2, padding=padding
        )
        etree.SubElement(
            stackings_group,
            f"{{{SVG_NS}}}line",
            attrib={
                "x1": f"{line_x1:.3f}",
                "y1": f"{line_y1:.3f}",
                "x2": f"{line_x2:.3f}",
                "y2": f"{line_y2:.3f}",
                "stroke": color,
                "stroke-width": line_stroke_width,
                "stroke-linecap": "round",
            },
        )

        arrow_len = SYMBOL_RADIUS * 1.2
        available = math.hypot(line_x2 - line_x1, line_y2 - line_y1)
        if available < arrow_len:
            arrow_len = max(0.0, available)
        if arrow_len <= 0.0:
            continue

        gap = stacking.arrow_gap or 0.0
        half = available / 2.0
        centered_tip = (
            (line_x1 + line_x2) / 2.0
            + ux * max(-half + arrow_len, min(gap, half - arrow_len)),
            (line_y1 + line_y2) / 2.0
            + uy * max(-half + arrow_len, min(gap, half - arrow_len)),
        )
        first_tip = (
            line_x1 + ux * max(0.0, min(gap, available)),
            line_y1 + uy * max(0.0, min(gap, available)),
        )
        second_tip = (
            line_x2 - ux * max(0.0, min(gap, available)),
            line_y2 - uy * max(0.0, min(gap, available)),
        )

        placement = stacking.arrow_placement
        if placement == "centered":
            _draw_filled_arrowhead(
                stackings_group, centered_tip, ux, uy, arrow_len, color
            )
        elif placement == "first-partner":
            _draw_filled_arrowhead(stackings_group, first_tip, ux, uy, arrow_len, color)
        elif placement == "second-partner":
            _draw_filled_arrowhead(
                stackings_group, second_tip, ux, uy, arrow_len, color
            )
        elif placement == "both-partners":
            _draw_filled_arrowhead(stackings_group, first_tip, ux, uy, arrow_len, color)
            _draw_filled_arrowhead(
                stackings_group, second_tip, ux, uy, arrow_len, color
            )
        elif placement == "opposing-partners":
            _draw_filled_arrowhead(
                stackings_group, first_tip, -ux, -uy, arrow_len, color
            )
            _draw_filled_arrowhead(
                stackings_group, second_tip, ux, uy, arrow_len, color
            )

    main_group.insert(insert_idx, stackings_group)


def add_nucleotide_circles(
    main_group: etree._Element,
    seq_group: etree._Element,
    coords: List[Tuple[float, float]],
    missing_res_numbers: List[int],
    phantom_positions: Optional[Set[int]],
    theme: ThemeSpec,
    main_scale: float,
    nucleotide_colors: Optional[Dict[str, str]] = None,
) -> None:
    if not theme.draw_circles:
        return

    children = list(main_group)
    try:
        insert_idx = children.index(seq_group)
    except ValueError:
        insert_idx = len(children)

    missing_set = set(missing_res_numbers)
    phantom_set = phantom_positions or set()
    circles_group = etree.Element(f"{{{SVG_NS}}}g", attrib={"id": "nucleotide-circles"})
    local_width = theme.circle_stroke_width

    for i, (x, y) in enumerate(coords):
        if (i + 1) in phantom_set:
            continue
        fill = theme.circle_fill
        stroke = theme.circle_stroke
        if (i + 1) in missing_set:
            stroke = MISSING_CIRCLE_STROKE
        elif (
            nucleotide_colors
            and str(i + 1) in nucleotide_colors
            and theme.apply_nucleotide_colors_to_circles
        ):
            svg_color = theme_color(nucleotide_colors[str(i + 1)], theme)
            fill = svg_color
            stroke = svg_color
        circle_attrib = {
            "cx": f"{x:.3f}",
            "cy": f"{y:.3f}",
            "r": f"{NUCLEOTIDE_RADIUS:.3f}",
            "fill": fill,
            "stroke": stroke,
            "stroke-width": f"{local_width:.4f}",
        }
        etree.SubElement(circles_group, f"{{{SVG_NS}}}circle", attrib=circle_attrib)

    main_group.insert(insert_idx, circles_group)


def remove_scripts(root: etree._Element) -> None:
    for script in root.findall(f".//{{{SVG_NS}}}script"):
        parent = script.getparent()
        if parent is not None:
            parent.remove(script)
    for script in root.findall(".//script"):
        parent = script.getparent()
        if parent is not None:
            parent.remove(script)


def remove_background_rectangles(root: etree._Element) -> None:
    for rect in list(root.findall(f".//{{{SVG_NS}}}rect")):
        parent = rect.getparent()
        if parent is not None:
            parent.remove(rect)
    for rect in list(root.findall(".//rect")):
        parent = rect.getparent()
        if parent is not None:
            parent.remove(rect)


def postprocess_svg(
    svg_content: str,
    strands: List[StrandInput],
    interactions: List[PuzzlerInteraction],
    stackings: List[PuzzlerStacking],
    missing_res_numbers: List[int],
    phantom_positions: Set[int],
    orig_to_new: List[int],
    nucleotide_colors: Optional[Dict[str, str]] = None,
    num_period: int = DEFAULT_NUM_PERIOD,
    labels: Optional[Dict[str, str]] = None,
    draw_backbone_flag: bool = True,
    theme: str = DEFAULT_THEME,
) -> str:
    root = etree.fromstring(svg_content.encode("utf-8"))
    theme_spec = THEMES[theme.lower()]

    update_css_styles(root)

    main_group = find_main_group(root)
    if main_group is None:
        return etree.tostring(root, encoding="UTF-8", xml_declaration=True).decode(
            "UTF-8"
        )

    main_scale = get_main_group_scale(main_group)
    coords = extract_nucleotide_coords(root)
    nucleotide_colors = _map_nucleotide_colors(nucleotide_colors, orig_to_new)

    seq_group = find_seq_group(main_group)

    if seq_group is not None:
        center_nucleotide_labels(
            seq_group,
            theme_spec,
            nucleotide_colors,
            missing_res_numbers,
            phantom_positions,
        )

    rnaplot_backbone_edges = (
        extract_rnaplot_backbone_edges(main_group, coords)
        if draw_backbone_flag
        else []
    )
    remove_rnaplot_base_pair_graphics(main_group)
    remove_backbone(main_group)

    if seq_group is not None and coords:
        if draw_backbone_flag:
            draw_backbone(
                main_group,
                seq_group,
                coords,
                strands,
                phantom_positions,
                orig_to_new,
                theme_spec,
                main_scale,
                nucleotide_colors,
                rnaplot_backbone_edges,
            )
        add_interaction_lines(
            main_group,
            seq_group,
            coords,
            interactions,
            theme_spec,
            main_scale,
        )
        add_nucleotide_circles(
            main_group,
            seq_group,
            coords,
            missing_res_numbers,
            phantom_positions,
            theme_spec,
            main_scale,
            nucleotide_colors,
        )
        add_stacking_markers(
            main_group,
            seq_group,
            coords,
            stackings,
            theme_spec,
            main_scale,
        )
        _add_nucleotide_numbers(
            main_group,
            seq_group,
            coords,
            strands,
            num_period,
            orig_to_new,
            labels,
            phantom_positions,
            theme_spec,
            main_scale,
        )

    if (
        seq_group is not None
        and theme_spec.show_nucleotide_labels
        and theme_spec.nucleotide_text_halo_color
        and theme_spec.nucleotide_text_halo_width > 0
    ):
        halo_group = copy.deepcopy(seq_group)
        halo_group.set("id", "nucleotide-halos")
        halo_group.attrib.pop("display", None)
        halo_color = theme_spec.nucleotide_text_halo_color
        halo_width = theme_spec.nucleotide_text_halo_width
        for text_elem in halo_group.iter():
            if not isinstance(text_elem.tag, str) or etree.QName(
                text_elem
            ).localname != "text":
                continue
            text_elem.set("fill", halo_color)
            text_elem.set("stroke", halo_color)
            text_elem.set("stroke-width", f"{halo_width:.3f}")
            text_elem.set("stroke-linejoin", "round")
            text_elem.attrib.pop("paint-order", None)
        children = list(main_group)
        try:
            halo_idx = children.index(seq_group)
        except ValueError:
            halo_idx = len(children)
        main_group.insert(halo_idx, halo_group)

    remove_scripts(root)
    remove_background_rectangles(root)

    return etree.tostring(root, encoding="UTF-8", xml_declaration=True).decode("UTF-8")


def _outward_directions(
    coords: List[Tuple[float, float]],
) -> List[Tuple[float, float]]:
    """Compute an outward-pointing unit vector for each nucleotide.

    The backbone bisector is computed for each residue and rotated 90°
    counter-clockwise.  Among the two perpendicular candidates the one
    that places the number tick farthest from all *other* nucleotide
    centres is chosen.
    """
    n = len(coords)
    if n == 0:
        return []
    if n == 1:
        return [(1.0, 0.0)]

    # Precompute bisectors.
    bisectors: List[Tuple[float, float]] = []
    for i in range(n):
        prev = coords[i - 1] if i > 0 else coords[i]
        nxt = coords[i + 1] if i < n - 1 else coords[i]
        dx1 = coords[i][0] - prev[0]
        dy1 = coords[i][1] - prev[1]
        dx2 = nxt[0] - coords[i][0]
        dy2 = nxt[1] - coords[i][1]
        len1 = math.hypot(dx1, dy1)
        len2 = math.hypot(dx2, dy2)
        ux1 = dx1 / len1 if len1 > 0 else 0.0
        uy1 = dy1 / len1 if len1 > 0 else 0.0
        ux2 = dx2 / len2 if len2 > 0 else 0.0
        uy2 = dy2 / len2 if len2 > 0 else 0.0
        bx = ux1 + ux2
        by = uy1 + uy2
        blen = math.hypot(bx, by)
        if blen > 0:
            bx /= blen
            by /= blen
        else:
            bx, by = 1.0, 0.0
        bisectors.append((bx, by))

    result: List[Tuple[float, float]] = []
    for i in range(n):
        bx, by = bisectors[i]
        # Two perpendicular candidates.
        cand_a = (-by, bx)
        cand_b = (by, -bx)

        best_dir = cand_a
        best_dist = -1.0
        for nx, ny in (cand_a, cand_b):
            tip_x = coords[i][0] + nx * (NUCLEOTIDE_RADIUS + NUMBER_TICK_LENGTH)
            tip_y = coords[i][1] + ny * (NUCLEOTIDE_RADIUS + NUMBER_TICK_LENGTH)
            min_d = float("inf")
            for j, (ox, oy) in enumerate(coords):
                if j == i:
                    continue
                d = math.hypot(tip_x - ox, tip_y - oy)
                if d < min_d:
                    min_d = d
            if min_d > best_dist:
                best_dist = min_d
                best_dir = (nx, ny)

        result.append(best_dir)
    return result


def _number_positions(
    strands: List[StrandInput],
    num_period: int,
    labels: Optional[Dict[str, str]] = None,
) -> List[Tuple[int, str]]:
    """Return (global-position-1-based, label-text) for numbered residues.

    Numbering restarts at 1 for each strand.  The first and last residue of
    every strand are always numbered, together with every *num_period*-th
    residue counted from the start of the strand.  Custom labels from the
    ``num_labels`` input dictionary override auto-generated labels.
    """
    result: List[Tuple[int, str]] = []
    if num_period <= 0:
        return result

    labels_by_global = labels or {}
    seen_global: set[int] = set()
    cumulative = 0

    for strand in strands:
        length = len(strand["sequence"])
        for intra_pos in range(1, length + 1):
            global_pos = cumulative + intra_pos
            label = None

            # Custom label takes priority.
            custom = labels_by_global.get(str(global_pos))
            if custom is not None:
                label = custom
            elif intra_pos == 1:
                label = str(intra_pos)
            elif intra_pos == length:
                label = str(intra_pos)
            elif intra_pos % num_period == 0:
                label = str(intra_pos)

            if label is not None and global_pos not in seen_global:
                result.append((global_pos, label))
                seen_global.add(global_pos)

        cumulative += length

    return sorted(result)


def _add_nucleotide_numbers(
    main_group: etree._Element,
    seq_group: etree._Element,
    coords: List[Tuple[float, float]],
    strands: List[StrandInput],
    num_period: int,
    orig_to_new: List[int],
    labels: Optional[Dict[str, str]] = None,
    phantom_positions: Optional[Set[int]] = None,
    theme: Optional[ThemeSpec] = None,
    main_scale: float = 1.0,
) -> None:
    """Draw tick lines and number labels at selected nucleotide positions."""
    numbers = _number_positions(strands, num_period, labels)
    phantom_set = phantom_positions or set()
    # Map original positions to phantom-included positions.
    shifted = []
    for p, lbl in numbers:
        pp = orig_to_new[p - 1]
        if pp not in phantom_set:
            shifted.append((pp, lbl))
    numbers = shifted
    if not numbers:
        return

    outward = _outward_directions(coords)

    children = list(main_group)
    try:
        insert_idx = children.index(seq_group)
    except ValueError:
        insert_idx = len(children)

    numbers_group = etree.Element(f"{{{SVG_NS}}}g", attrib={"id": "nucleotide-numbers"})
    number_color = theme.number_color if theme is not None else NUMBER_COLOR
    local_tick_width = theme.number_stroke_width if theme is not None else 1.0

    for global_pos, label_text in numbers:
        idx = global_pos - 1
        if idx < 0 or idx >= len(coords):
            continue
        cx, cy = coords[idx]
        nx, ny = outward[idx]
        tick_start_x = cx + nx * NUCLEOTIDE_RADIUS
        tick_start_y = cy + ny * NUCLEOTIDE_RADIUS
        tick_end_x = cx + nx * (NUCLEOTIDE_RADIUS + NUMBER_TICK_LENGTH)
        tick_end_y = cy + ny * (NUCLEOTIDE_RADIUS + NUMBER_TICK_LENGTH)
        etree.SubElement(
            numbers_group,
            f"{{{SVG_NS}}}line",
            attrib={
                "x1": f"{tick_start_x:.3f}",
                "y1": f"{tick_start_y:.3f}",
                "x2": f"{tick_end_x:.3f}",
                "y2": f"{tick_end_y:.3f}",
                "stroke": number_color,
                "stroke-width": f"{local_tick_width:.4f}",
            },
        )
        label_x = cx + nx * (NUCLEOTIDE_RADIUS + NUMBER_TICK_LENGTH + NUMBER_GAP)
        label_y = cy + ny * (NUCLEOTIDE_RADIUS + NUMBER_TICK_LENGTH + NUMBER_GAP)
        etree.SubElement(
            numbers_group,
            f"{{{SVG_NS}}}text",
            attrib={
                "x": f"{label_x:.3f}",
                "y": f"{label_y:.3f}",
                "fill": number_color,
                "font-size": NUMBER_FONT_SIZE,
                "font-weight": NUMBER_FONT_WEIGHT,
                "font-family": "sans-serif",
                "text-anchor": "middle",
                "dominant-baseline": "central",
            },
        )
        numbers_group[-1].text = label_text

    main_group.insert(insert_idx, numbers_group)


def ensure_svg_viewbox(svg_content: str) -> str:
    """Add viewBox and preserveAspectRatio to the SVG root if missing."""
    root = etree.fromstring(svg_content.encode("utf-8"))
    width = root.get("width")
    height = root.get("height")

    if width and height:
        # Strip optional units such as px or pt.
        w_str = width.replace("px", "").replace("pt", "").strip()
        h_str = height.replace("px", "").replace("pt", "").strip()
        try:
            w = float(w_str)
            h = float(h_str)
            if not root.get("viewBox"):
                root.set("viewBox", f"0 0 {w} {h}")
            root.set("width", f"{w * SVG_OUTPUT_SCALE:.2f}")
            root.set("height", f"{h * SVG_OUTPUT_SCALE:.2f}")
            root.set("preserveAspectRatio", "xMidYMid meet")
        except ValueError:
            pass

    return etree.tostring(root, encoding="UTF-8", xml_declaration=True).decode("UTF-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="RNApuzzler wrapper script.")
    parser.add_argument(
        "json_file",
        type=str,
        help="Path to the input JSON file for RNApuzzler.",
    )
    args = parser.parse_args()

    try:
        data = load_and_validate_json(args.json_file)
        (
            sequence,
            structure,
            interactions,
            stackings,
            missing_res_numbers,
            phantom_positions,
            orig_to_new,
        ) = preprocess(data)
        svg_content = generate_rnapuzzler_svg(sequence, structure)
        theme = (data.get("theme") or DEFAULT_THEME).lower()
        theme_spec = THEMES[theme]
        nucleotide_colors = data.get("nucleotide_colors")
        num_period = data.get("num_period")
        if num_period is None:
            num_period = theme_spec.default_num_period
        labels = data.get("num_labels")
        draw_backbone_flag = data.get("draw_backbone")
        if draw_backbone_flag is None:
            draw_backbone_flag = True
        postprocessed = postprocess_svg(
            svg_content,
            data["strands"],
            interactions,
            stackings,
            missing_res_numbers,
            phantom_positions,
            orig_to_new,
            nucleotide_colors,
            num_period=num_period,
            labels=labels,
            draw_backbone_flag=draw_backbone_flag,
            theme=theme,
        )

        with open("raw.svg", "w", encoding="utf-8") as f:
            f.write(postprocessed)

        if data.get("debug", False):
            with open("clean.svg", "w", encoding="utf-8") as f:
                f.write(ensure_svg_viewbox(postprocessed))
        else:
            inkscape_cmd = [
                "inkscape",
                "raw.svg",
                "--export-area-drawing",
                "--export-filename=output.svg",
            ]
            subprocess.run(inkscape_cmd, capture_output=True, text=True, check=True)

            svgcleaner_cmd = ["svgcleaner", "output.svg", "clean.svg"]
            subprocess.run(svgcleaner_cmd, capture_output=True, text=True, check=True)

            with open("clean.svg", "r", encoding="utf-8") as f:
                cleaned = f.read()
            with open("clean.svg", "w", encoding="utf-8") as f:
                f.write(ensure_svg_viewbox(cleaned))

    except Exception as e:
        print(f"Processing failed: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
