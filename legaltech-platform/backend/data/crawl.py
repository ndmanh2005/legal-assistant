"""Fetch a reviewed manifest of public HTML documents into the ingest schema."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser
import httpx
from bs4 import BeautifulSoup

async def crawl(manifest: Path, output: Path):
    entries = json.loads(manifest.read_text(encoding='utf-8-sig'))
    if not isinstance(entries, list):
        raise ValueError('Manifest must be a JSON array')
    output.mkdir(parents=True, exist_ok=True)
    reports = []
    robots = {}
    async with httpx.AsyncClient(timeout=30, follow_redirects=False, headers={'User-Agent':'LegaltechResearchBot/1.0'}) as client:
        for entry in entries:
            url = entry.get('source_url', '')
            try:
                parsed = urlparse(url)
                if parsed.scheme != 'https' or not parsed.hostname:
                    raise ValueError('Only explicit HTTPS URLs are accepted')
                origin = f'{parsed.scheme}://{parsed.netloc}'
                if origin not in robots:
                    response = await client.get(origin + '/robots.txt')
                    robot = RobotFileParser()
                    if response.status_code == 404:
                        robot.parse(['User-agent: *','Allow: /'])
                    else:
                        response.raise_for_status()
                        robot.parse(response.text.splitlines())
                    robots[origin] = robot
                if not robots[origin].can_fetch('LegaltechResearchBot',url):
                    raise ValueError('robots.txt disallows this URL')
                data = bytearray()
                async with client.stream('GET',url) as response:
                    response.raise_for_status()
                    if 'text/html' not in response.headers.get('content-type',''):
                        raise ValueError('HTML required; extract/OCR PDFs separately and review them')
                    async for block in response.aiter_bytes():
                        data.extend(block)
                        if len(data)>5_000_000:
                            raise ValueError('HTML exceeds 5 MB')
                soup=BeautifulSoup(bytes(data),'html.parser')
                node=soup.select_one(entry['content_selector'])
                if node is None:
                    raise ValueError('Content selector did not match')
                for unwanted in node.select('script,style,nav,footer'):
                    unwanted.decompose()
                content=node.get_text('\n',strip=True)
                if len(content)<30:
                    raise ValueError('Extracted content is too short')
                result={k:v for k,v in entry.items() if k!='content_selector'}
                result['content']=content
                filename=hashlib.sha256(entry['number'].encode()).hexdigest()[:24]+'.json'
                target=output/filename
                temp=target.with_suffix('.tmp')
                temp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
                temp.replace(target)
                reports.append({'number':entry['number'],'status':'downloaded','file':filename})
            except Exception as exc:
                reports.append({'url':url,'status':'failed','reason':str(exc)})
            await asyncio.sleep(1)
    (output/'crawl-report.log').write_text(json.dumps(reports,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(reports,ensure_ascii=True,indent=2))
    if any(r['status']=='failed' for r in reports):
        raise SystemExit(1)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    asyncio.run(crawl(args.manifest,args.output))
