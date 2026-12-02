"""Browser acceptance against the running service (install optional browser group)."""
import argparse
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--screenshot',type=Path,default=Path('docs/images/dispatch-dashboard.png'))
    args=parser.parse_args()
    base=os.getenv('API_URL','http://127.0.0.1:8000')
    with sync_playwright() as pw:
        executable=os.getenv('CHROMIUM_PATH')
        launch={'headless':True}
        if executable: launch['executable_path']=executable
        browser=pw.chromium.launch(**launch)
        page=browser.new_page(viewport={'width':1400,'height':1000},accept_downloads=True)
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(base,wait_until='networkidle')
        page.locator('#size').fill('25')
        page.locator('#strategy').select_option('greedy')
        page.locator('#generate').click()
        page.locator('#submit').click()
        expect(page.locator('#batchStatus')).to_contain_text('COMPLETED',timeout=90000)
        expect(page.locator('#distance')).to_contain_text('km')
        expect(page.locator('#sla')).to_contain_text('%')
        expect(page.locator('#stops tr')).to_have_count(25)
        assert page.locator('#map polyline').count()>0
        page.locator('#routeFilter').select_option(index=1)
        assert page.locator('#map polyline').count()==1
        page.locator('#routeFilter').select_option(value='')
        with page.expect_download() as downloaded:
            page.locator('#download').click()
        geojson=json.loads(Path(downloaded.value.path()).read_text())
        assert geojson['type']=='FeatureCollection'
        assert sum(f['geometry']['type']=='Point' for f in geojson['features'])==25
        assert not errors,errors
        args.screenshot.parent.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(args.screenshot),full_page=True)
        browser.close()
    print('PASS: browser submission, route rendering, vehicle filter and GeoJSON export')

if __name__=='__main__': main()
