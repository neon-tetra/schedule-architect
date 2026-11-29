"""Named Polars frames as one zip of parquet files, for sending a solve to the worker and back."""
import io
import zipfile

import polars as pl


def pack(frames: dict[str, pl.DataFrame]) -> bytes:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zipped:
        for name, frame in frames.items():
            parquet = io.BytesIO()
            frame.write_parquet(parquet)
            zipped.writestr(f"{name}.parquet", parquet.getvalue())
    return archive.getvalue()


def unpack(data: bytes) -> dict[str, pl.DataFrame]:
    with zipfile.ZipFile(io.BytesIO(data)) as zipped:
        return {name.removesuffix(".parquet"): pl.read_parquet(io.BytesIO(zipped.read(name)))
                for name in zipped.namelist()}
