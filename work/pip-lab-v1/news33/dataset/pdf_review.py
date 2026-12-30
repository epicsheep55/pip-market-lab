"""Single issuer CDN check. Read a small number of public business lines in memory."""
from pathlib import Path
from runpy import run_path
import json,re,zlib

HERE=Path(__file__).resolve().parent
URL="https://s206.q4cdn.com/479360582/files/doc_financials/2026/q3/2026q3-alphabet-earnings-release.pdf"


def streams(data):
    values = {}
    for found in re.finditer(rb"(\d+)\s+0\s+obj\b(.*?)endobj",data,re.S):
        i=int(found[1])
        obj=found[2]
        if b"stream" in obj:
            head,obj=obj.split(b"stream",1)
            obj=obj.rsplit(b"endstream",1)[0].lstrip(b"\r\n")
            if b"/FlateDecode" in head:
                try:
                    obj=zlib.decompressobj().decompress(obj,2_000_000)
                except zlib.error:
                    continue
            if b"/Image" in head:
                continue
        values[i]=obj
    return values


def extract(data):
    values=streams(data)
    maps={}
    for ident,track in values.items():
        if b"begincmap" not in track:
            continue
        table={}
        for block in re.findall(rb"beginbfchar(.*?)endbfchar",track,re.S):
            for a,b in re.findall(rb"<(\w+)>\s*<(\w+)>",block):
                table[int(a,16)]=bytes.fromhex(b.decode()).decode("utf-16-be","replace")
        for block in re.findall(rb"beginbfrange(.*?)endbfrange",track,re.S):
            for a,b,c in re.findall(rb"<(\w+)>\s*<(\w+)>\s*<(\w+)>",block):
                start=int(a,16)
                for k in range(start,min(int(b,16)+1,start+2000)):
                    if int(c,16)+k-start<0x110000:
                        table[k]=chr(int(c,16)+k-start)
        maps[ident]=table
    fonts={}
    for i,val in values.items():
        cm=re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R",val)
        if cm:
            fonts[i]=maps.get(int(cm[1]),{})
    pages=[]
    for _,obj in values.items():
        info=re.search(rb"/Resources\s+(\d+) 0 R\s+/Contents\s+(\d+) 0 R",obj)
        if not info:
            continue
        page=values[int(info[2])]
        resource=values[int(info[1])]
        fontref=re.search(rb"/Font\s+(\d+) 0 R",resource)
        if not fontref:
            continue
        byfont={a:fonts[int(b)] for a,b in re.findall(rb"/(F\w+)\s+(\d+)\s+0\s+R",values[int(fontref[1])]) if int(b) in fonts}
        table={}
        words=[]
        pattern=rb"/(F\w+)\s+[-0-9.]+\s+Tf|<([a-fA-F0-9]+)>|\(((?:\\.|[^\\()])*)\)|\b(ET|Td|TD|Tm)\b"
        for f,c,t,br in re.findall(pattern,page):
            if f:
                table=byfont.get(f,{})
            elif c:
                n=4 if len(c)%4==0 else 2
                words.append("".join(table.get(int(c[x:x+n],16),"?") for x in range(0,len(c),n)))
            elif t:
                piece=re.sub(rb"\\([\\()])",rb"\1",t)
                words.append("".join(table.get(int.from_bytes(piece[k:k+2],"big"),"?") for k in range(0,len(piece),2)))
            elif br:
                words.append(" ")
        pages.append(" ".join("".join(words).split()))
    print("counts",len(values),len(maps),len(byfont),[len(x) for x in pages][:5],flush=True)
    print("start",ascii(pages[0][:370]),flush=True)
    for text in pages[1:2]:
        for m in list(re.finditer(r"class a|class c|GOOGL",text,re.I))[:3]:
            print(ascii(text[max(m.start()-15,0):m.end()+80]),flush=True)


if __name__=="__main__":
    log=HERE/"log/googl-pdf.json"
    if log.exists():
        raise ValueError("already_read")
    rec,data=run_path(str(HERE/"read_issuer.py"))["get"]("GOOGL",URL)
    with log.open("xb") as file:
        file.write((json.dumps(rec,sort_keys=True,indent=2)+"\n").encode())
    print(rec["status"],rec["http"],rec.get("bytes"),flush=True)
    if data and data.startswith(b"%PDF"):
        extract(data)
        while True:
            cmd=input("Review> ").strip()
            if cmd=="done":
                break
            if cmd=="local":
                run_path(str(HERE/"pdf_review.py"))["extract"](data)
