import pathlib
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(r"E:\MOD\CellToSingularity-Trainer")
SRC = ROOT / "trainer.lua"
OUT = ROOT / "CellToSingularity_Trainer.CT"
EXTRACTED = ROOT / "_ct_extracted.lua"

lua = SRC.read_text(encoding="utf-8")
if "]]>" in lua:
    raise SystemExit("Trainer Lua contains ']]>' and cannot be safely wrapped in CDATA")

ct = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<CheatTable CheatEngineTableVersion="46">\n'
    '  <CheatEntries/>\n'
    '  <UserdefinedSymbols/>\n'
    '  <LuaScript><![CDATA[\n'
    + lua
    + '\n]]></LuaScript>\n'
    '</CheatTable>\n'
)
OUT.write_text(ct, encoding="utf-8", newline="\n")

# 校验 XML 和 CDATA 取出后的脚本内容。
root = ET.parse(OUT).getroot()
script_el = root.find("LuaScript")
if script_el is None or script_el.text is None:
    raise SystemExit("LuaScript element missing")
extracted = script_el.text
if extracted.strip("\n") != lua.strip("\n"):
    raise SystemExit("Extracted Lua differs from trainer.lua")
EXTRACTED.write_text(extracted, encoding="utf-8", newline="\n")
print(f"WROTE {OUT} ({OUT.stat().st_size} bytes)")
print(f"LUA {len(lua)} chars, CDATA-safe, XML OK")
