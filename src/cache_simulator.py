from __future__ import annotations

import argparse
import csv
import math
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


SUPPORTED_POLICIES = {"direct", "set-associative"}


@dataclass(frozen=True)
class CacheConfig:
    cache_type: str
    cache_size: int
    block_size: int
    nway: int
    word_size: int = 4
    address_bits: int = 32

    @property
    def num_blocks(self) -> int:
        return self.cache_size // self.block_size

    @property
    def num_sets(self) -> int:
        if self.cache_type == "direct":
            return self.num_blocks
        return self.cache_size // (self.block_size * self.nway)

    @property
    def block_offset_bits(self) -> int:
        return int(math.log2(self.block_size))

    @property
    def index_bits(self) -> int:
        return 0 if self.num_sets == 1 else int(math.log2(self.num_sets))

    @property
    def tag_bits(self) -> int:
        return self.address_bits - self.block_offset_bits - self.index_bits


@dataclass(frozen=True)
class AccessResult:
    access_number: int
    address_hex: str
    set_index: str
    tag: str
    result: str
    note: str = ""


@dataclass(frozen=True)
class SimulationSummary:
    accesses: int
    hits: int
    misses: int
    unaligned_accesses: int
    hit_rate: float
    miss_rate: float


@dataclass(frozen=True)
class SimulationReport:
    config: CacheConfig
    results: list[AccessResult]
    summary: SimulationSummary


def is_power_of_two(value: int) -> bool:
    return value > 0 and (value & (value - 1)) == 0


def validate_config(config: CacheConfig) -> None:
    if config.cache_type not in SUPPORTED_POLICIES:
        raise ValueError(f"Unsupported cache type: {config.cache_type}")

    if not is_power_of_two(config.cache_size):
        raise ValueError("Cache size must be a power of two.")

    if not is_power_of_two(config.block_size):
        raise ValueError("Block size must be a power of two.")

    if config.block_size > config.cache_size:
        raise ValueError("Block size cannot be greater than cache size.")

    if config.cache_type == "set-associative":
        if not is_power_of_two(config.nway):
            raise ValueError("n-way value must be a power of two.")
        if config.nway <= 0:
            raise ValueError("n-way value must be positive.")
        if config.cache_size % (config.block_size * config.nway) != 0:
            raise ValueError(
                "Cache size must be divisible by block size multiplied by associativity."
            )
        if config.num_sets <= 0:
            raise ValueError("Invalid configuration: computed set count is zero.")
    else:
        if config.nway != 1:
            raise ValueError("Direct-mapped cache must use nway=1.")


def parse_address_trace(memory_file: Path) -> list[int]:
    addresses: list[int] = []
    for raw_line in memory_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        addresses.append(int(line, 16))
    return addresses


def format_bits(value: int, width: int) -> str:
    if width == 0:
        return "-"
    return format(value, f"0{width}b")


def simulate_cache(config: CacheConfig, addresses: Iterable[int]) -> SimulationReport:
    validate_config(config)

    if config.cache_type == "direct":
        cache: list[int | None] = [None] * config.num_sets
    else:
        cache = [deque(maxlen=config.nway) for _ in range(config.num_sets)]

    results: list[AccessResult] = []
    hits = 0
    misses = 0
    unaligned = 0

    for access_number, address in enumerate(addresses, start=1):
        address_hex = f"0x{address:08x}"

        if address % config.word_size != 0:
            unaligned += 1
            results.append(
                AccessResult(
                    access_number=access_number,
                    address_hex=address_hex,
                    set_index="-",
                    tag="-",
                    result="UNALIGNED",
                    note=f"Address is not aligned to {config.word_size} bytes.",
                )
            )
            continue

        set_index = 0
        if config.num_sets > 1:
            set_index = (address >> config.block_offset_bits) & (config.num_sets - 1)

        tag = address >> (config.block_offset_bits + config.index_bits)
        set_index_bits = format_bits(set_index, config.index_bits)
        tag_bits = format_bits(tag, config.tag_bits)

        if config.cache_type == "direct":
            hit = cache[set_index] == tag
            if not hit:
                cache[set_index] = tag
        else:
            current_set = cache[set_index]
            hit = tag in current_set
            if hit:
                current_set.remove(tag)
                current_set.append(tag)
            else:
                current_set.append(tag)

        if hit:
            hits += 1
            result = "HIT"
        else:
            misses += 1
            result = "MISS"

        results.append(
            AccessResult(
                access_number=access_number,
                address_hex=address_hex,
                set_index=set_index_bits,
                tag=tag_bits,
                result=result,
            )
        )

    access_count = len(results)
    effective_accesses = hits + misses
    hit_rate = (hits / effective_accesses) if effective_accesses else 0.0
    miss_rate = (misses / effective_accesses) if effective_accesses else 0.0

    summary = SimulationSummary(
        accesses=access_count,
        hits=hits,
        misses=misses,
        unaligned_accesses=unaligned,
        hit_rate=hit_rate,
        miss_rate=miss_rate,
    )
    return SimulationReport(config=config, results=results, summary=summary)


def write_text_report(report: SimulationReport, output_file: Path) -> None:
    output_file.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "Cache Simulation Report",
        "=======================",
        f"Policy: {report.config.cache_type}",
        f"Cache size: {report.config.cache_size} bytes",
        f"Block size: {report.config.block_size} bytes",
        f"Associativity: {report.config.nway}-way",
        f"Set count: {report.config.num_sets}",
        "",
        "Per-access results",
        "------------------",
    ]

    for result in report.results:
        line = (
            f"{result.access_number:04d} | {result.address_hex} | "
            f"tag={result.tag} | set={result.set_index} | {result.result}"
        )
        if result.note:
            line += f" | {result.note}"
        lines.append(line)

    lines.extend(
        [
            "",
            "Summary",
            "-------",
            f"Accesses: {report.summary.accesses}",
            f"Hits: {report.summary.hits}",
            f"Misses: {report.summary.misses}",
            f"Unaligned accesses: {report.summary.unaligned_accesses}",
            f"Hit rate: {report.summary.hit_rate * 100:.2f}%",
            f"Miss rate: {report.summary.miss_rate * 100:.2f}%",
        ]
    )
    output_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_csv_report(report: SimulationReport, output_file: Path) -> None:
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with output_file.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["access_number", "address", "tag", "set_index", "result", "note"])
        for result in report.results:
            writer.writerow(
                [
                    result.access_number,
                    result.address_hex,
                    result.tag,
                    result.set_index,
                    result.result,
                    result.note,
                ]
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze memory traces using a direct-mapped or set-associative cache simulator."
    )
    parser.add_argument(
        "--type",
        choices=["d", "s"],
        required=True,
        help="d for direct-mapped, s for set-associative.",
    )
    parser.add_argument("--cache-size", type=int, required=True, help="Total cache size in bytes.")
    parser.add_argument("--block-size", type=int, required=True, help="Block size in bytes.")
    parser.add_argument(
        "--nway",
        type=int,
        default=1,
        help="Associativity for set-associative mode. Ignored for direct-mapped.",
    )
    parser.add_argument("--memfile", required=True, help="Path to a text file of hexadecimal addresses.")
    parser.add_argument(
        "--output",
        default="cache_report.txt",
        help="Path to the human-readable report file.",
    )
    parser.add_argument(
        "--csv-output",
        default="cache_report.csv",
        help="Path to the CSV report file.",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()

    cache_type = "direct" if args.type == "d" else "set-associative"
    config = CacheConfig(
        cache_type=cache_type,
        cache_size=args.cache_size,
        block_size=args.block_size,
        nway=1 if cache_type == "direct" else args.nway,
    )

    memory_file = Path(args.memfile)
    if not memory_file.exists():
        raise FileNotFoundError(f"Memory trace not found: {memory_file}")

    addresses = parse_address_trace(memory_file)
    report = simulate_cache(config, addresses)

    write_text_report(report, Path(args.output))
    write_csv_report(report, Path(args.csv_output))

    print("Simulation complete.")
    print(f"Text report: {Path(args.output).resolve()}")
    print(f"CSV report: {Path(args.csv_output).resolve()}")
    print(f"Hit rate: {report.summary.hit_rate * 100:.2f}%")


if __name__ == "__main__":
    main()
