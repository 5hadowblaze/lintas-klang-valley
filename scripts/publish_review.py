"""Publish the current recorded browser walkthrough and an event-matched refinement comparison."""
from pathlib import Path
import html
import argparse
import json
import subprocess

root=Path(__file__).resolve().parents[1]
evidence=root/'evidence'
parser=argparse.ArgumentParser();parser.add_argument('series',nargs='?',default='release');args=parser.parse_args()
final=evidence/args.series
shots=[
 ('01-region','From the valley to KLCC','Orbit the regional map, descend to the Petronas Towers and continue to Port Klang.'),
 ('02-transfers','One traveller, four legs','Follow one Petaling Jaya–Kuala Lumpur traveller from the first walk to the final walk, then inspect the step-free request.'),
 ('03-riders','Bicycle and motorcycle','Follow two different riders through the mapped network.'),
 ('04-kerb','Taxi pickup and delivery','Watch the same taxi change from empty to occupied and back. Inspect the delivery vehicle during loading.'),
 ('05-car','A morning drive and a junction queue','Follow a Klang–Petaling Jaya car and switch overhead. A separate Kajang SUMO experiment shows a queued car and a signal-controlled turn.'),
 ('06-station','Bus stop and rail interchange','Inspect PJ133 Sheraton PJ, an elevated train at Taman Jaya, the KLCC tunnel cutaway and KL Sentral departures.'),
 ('07-comparison','One clock, two scenarios','Compare the default and doubled Kajang feeder scenarios. Inspect the corridor difference, pause, scrub backward and resume.'),
 ('08-recovery','Dense city, outer area and feed interruption','Pan across KLCC, resize the running browser and inspect retained GPS positions after an interrupted refresh.'),
 ('09-portrait','The mobile viewport','Inspect downtown and Kuala Langat with the map and clock at the native 420 × 800 viewport.'),
]
def meta(path):return json.loads(path.read_text())
def event_time(doc,name):return next(e['seconds'] for e in doc['events'] if e['event']==name)
def run(*args):subprocess.run(args,check=True)
items=[]
for slug,title,description in shots:
    doc=meta(final/(slug+'.json'))
    if doc['errors'] or doc['issue']:raise ValueError('Incomplete recording: '+slug)
    movie=final/doc['video']
    if not movie.is_file():raise FileNotFoundError(movie)
    for_preview={'01-region':5.8,'02-transfers':6,'03-riders':4,'04-kerb':6,'05-car':17,'06-station':5,'07-comparison':7,'08-recovery':6,'09-portrait':3}
    poster=final/(slug+'-poster.jpg')
    preview_time=min(for_preview[slug],max(0,doc['events'][-1]['seconds']-.5))
    run('ffmpeg','-y','-v','error','-ss',str(preview_time),'-i',str(movie),'-frames:v','1','-vf','scale=-2:min(650\\,ih)','-q:v','4',str(poster))
    if not poster.is_file():raise RuntimeError('Missing preview for '+slug)
    bundle=f'{args.series}/{slug}'
    items.append(f'<article id="{slug}"><video controls preload="none" playsinline poster="{bundle}-poster.jpg"><source src="{bundle}.mp4" type="video/mp4"></video><div><h2>{html.escape(title)}</h2><p>{html.escape(description)}</p><footer><a href="{bundle}.mp4">Open recording</a> · <a href="{bundle}.json">Camera and events</a> · <a href="{bundle}.frames.json">Frame timing</a></footer></div></article>')
old=meta(evidence/'before/01-region.json');new=meta(final/'01-region.json')
pair=evidence/'matched-region.mp4'
run('ffmpeg','-y','-v','error','-ss',str(event_time(old,'Orbit')),'-i',str(evidence/'before'/old['video']),'-ss',str(event_time(new,'Orbit')),'-i',str(final/new['video']),'-filter_complex','[0:v]scale=720:450,setsar=1[l];[1:v]scale=720:450,setsar=1[r];[l][r]hstack=inputs=2,fps=25,format=yuv420p','-t','7.0','-c:v','libx264','-preset','veryfast','-crf','19','-movflags','+faststart',str(pair))
compare={'anchor':'Orbit','offsetsSeconds':[event_time(old,'Orbit'),event_time(new,'Orbit')],'leftBuild':old['build'],'rightBuild':new['build'],'sourceVideos':['before/'+old['video'],args.series+'/'+new['video']]}
(evidence/'matched-region.json').write_text(json.dumps(compare,indent=2))
css="""*{box-sizing:border-box}body{margin:0;background:#f4f4ed;color:#20332c;font:16px/1.5 system-ui,sans-serif}main{max-width:1220px;margin:auto;padding:32px 24px 80px}nav,footer{font-size:13px}a{color:#225949;text-underline-offset:3px}h1{font-size:clamp(32px,4vw,54px);letter-spacing:-.06em;line-height:1.1;margin:26px 0 8px}h2{font-size:21px;line-height:1.25;letter-spacing:-.035em;margin:0 0 5px}header p{margin:0 0 18px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,410px),1fr));gap:20px}article,section{background:#fffef8;border:1px solid #d3d9cc;border-radius:12px;overflow:hidden}article>div,section{padding:16px 18px}article p{margin:6px 0 14px}video{display:block;width:100%;aspect-ratio:16/10;background:#22382f;object-fit:contain}#s9 video{aspect-ratio:16/10}section{margin:24px 0}section video{max-width:850px;aspect-ratio:16/5;margin-right:auto}small{color:#5d685e}@media(max-width:600px){main{padding:18px 12px 48px}.grid{gap:12px}}"""
doc=f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Lintas · Recorded walkthrough</title><style>{css}</style><main><nav><a href="/">Open Lintas</a> · <a href="REVIEW.md">Timestamped review</a> · <a href="frame-pacing.json">Desktop benchmark</a> · <a href="people-day.mp4">Watch the population change through the day</a></nav><header><h1>Klang Valley in motion</h1><p>Actual browser recordings from Lintas. Model day 15 October 2025, Asia/Kuala_Lumpur. <small>Build {new['build'][:8]} · {new['runId']} · seed 2025.</small></p></header><div class="grid">{''.join(items)}</div><section><h2>Matched camera refinement</h2><p>The original recording is on the left and the release is on the right. Both begin at the Orbit interaction. Watch the descent into KLCC.</p><video controls preload="metadata" src="matched-region.mp4"></video><footer><a href="matched-region.json">Alignment and build records</a> · <a href="before/01-region.webm">Original full capture</a></footer></section></main></html>'''
prior_path=evidence/'before/02-central-market.json'
if prior_path.exists() and args.series=='verified':
    prior=meta(prior_path)
    current=meta(final/'02-transfers.json')
    # Match the last 1.75 seconds of egress and the first 0.65 seconds of arrival.
    sources=[evidence/'before'/prior['video'],final/current['video']]
    times=[event_time(item,'Destination')-1.75 for item in (prior,current)]
    run('ffmpeg','-y','-v','error','-ss',str(times[0]),'-i',str(sources[0]),
        '-ss',str(times[1]),'-i',str(sources[1]),'-filter_complex',
        '[0:v]scale=720:450,setsar=1[l];[1:v]scale=720:450,setsar=1[r];[l][r]hstack=inputs=2,fps=25,format=yuv420p',
        '-t','2.4','-c:v','libx264','-preset','veryfast','-crf','19','-movflags','+faststart',str(evidence/'matched-arrival.mp4'))
    record={'anchor':'Destination','matchedArrivalSeconds':1.75,'offsetsSeconds':times,
            'leftBuild':prior['build'],'rightBuild':current['build'],'sourceVideos':[str(p.relative_to(evidence)) for p in sources]}
    (evidence/'matched-arrival.json').write_text(json.dumps(record,indent=2))
    doc=doc.replace('</main>', '<section><h2>Arrival at Central Market</h2><p>The left replay ends in the river. The corrected walk on the right reaches the mapped market entrance. Both travellers reach the end of their route 1.75 seconds into the recording.</p><video controls preload="metadata" src="matched-arrival.mp4"></video><footer><a href="matched-arrival.json">Timing and source recordings</a></footer></section></main>')
(evidence/'index.html').write_text(doc)
print('Published',len(items),'recordings and',doc.count('<section><h2>'),'matched comparisons')
