import io, os, json, re, math, base64, tempfile, subprocess
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import streamlit as st
from yt_dlp import YoutubeDL
from openai import OpenAI
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Flowable
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from xml.sax.saxutils import escape

st.set_page_config(page_title="Sketchbook Notes",page_icon="📒")
st.title("📒 Sketchbook AI Notes")
st.info("Cloud edition: no software installation needed on your device. Only process videos you have permission to download and analyze. Video availability and cloud resources may limit processing.")
st.caption("From permitted YouTube videos to notebook-style illustrated PDF notes")

def run(*args):
    completed=subprocess.run(args,capture_output=True,text=True)
    if completed.returncode: raise RuntimeError(completed.stderr[-1200:])
    return completed.stdout.strip()

def normalize(url):
    u=urlparse(url.strip());host=(u.hostname or '').lower()
    if u.scheme!='https' or host not in ('youtu.be','youtube.com','www.youtube.com','m.youtube.com'):
        raise ValueError('Enter an HTTPS YouTube video URL')
    id=u.path.strip('/') if host=='youtu.be' else (parse_qs(u.query).get('v',[''])[0] if u.path=='/watch' else u.path.strip('/').split('/')[-1])
    if not re.fullmatch('[A-Za-z0-9_-]{11}',id):raise ValueError('Enter a single video URL')
    return 'https://www.youtube.com/watch?v='+id

def ask(client,prompt,images=None,limit=1800,json_mode=False):
    content=[{'type':'text','text':prompt}]
    for t,raw in (images or []):
        content.append({'type':'text','text':f'Video timestamp: {t} seconds'})
        content.append({'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(raw).decode(),'detail':'high'}})
    kw={'model':'gpt-4.1-mini','messages':[{'role':'user','content':content}],'max_tokens':limit}
    if json_mode:kw['response_format']={'type':'json_object'}
    return client.chat.completions.create(**kw).choices[0].message.content

def reduce_notes(client,notes):
    while len(notes)>7:
        notes=[ask(client,'Merge these chronological notes accurately, retaining important formulas and precise relationships:\n'+'\n'.join(notes[i:i+4])) for i in range(0,len(notes),4)]
    return notes

class Chart(Flowable):
    def __init__(self,items):
        super().__init__();self.items=[str(x)[:125] for x in items][:7];self.width=465;self.height=54*len(self.items)+8
    def draw(self):
        c=self.canv
        for i,item in enumerate(self.items):
            y=self.height-54*(i+1)+10
            c.setStrokeColor(HexColor('#9274b8'));c.setFillColor(HexColor('#f3eafe') if i%2==0 else HexColor('#fff2bf'))
            c.roundRect(10,y,445,40,10,fill=1,stroke=1)
            c.setFillColor(HexColor('#26263a'));c.setFont('Notebook',9)
            parts=[item[k:k+72] for k in range(0,len(item),72)][:2]
            for j,line in enumerate(parts):c.drawCentredString(232,y+24-12*j,line)
            if i<len(self.items)-1:
                c.line(232,y,232,y-10);c.line(228,y-6,232,y-10);c.line(236,y-6,232,y-10)

def make_pdf(data,url):
    out=io.BytesIO()
    preferred=Path(__file__).with_name('Handwriting.ttf')
    search=[preferred,Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),Path('/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf')]
    found=next((str(f) for f in search if f.exists()),None)
    if found:pdfmetrics.registerFont(TTFont('Notebook',found))
    else:pdfmetrics.registerFont(TTFont('Notebook','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
    style=ParagraphStyle('body',fontName='Notebook',fontSize=10,leading=16,spaceAfter=8,textColor=HexColor('#29283c'))
    sub=ParagraphStyle('sub',parent=style,fontSize=14,leading=20,spaceBefore=18,textColor=HexColor('#7760a8'))
    heading=ParagraphStyle('heading',parent=sub,fontSize=22,leading=30)
    doc=SimpleDocTemplate(out,pagesize=(595,842),leftMargin=60,rightMargin=60,topMargin=58,bottomMargin=55)
    safe=lambda v:escape(str(v))
    story=[Paragraph(safe(data.get('title','Study Notes')),heading),Paragraph('KEY POINTS • DETAILS • FLOWCHARTS • RECAP',style),Paragraph('Source: '+safe(url),ParagraphStyle('source',parent=style,fontSize=8))]
    for i,section in enumerate(data.get('sections',[]),1):
        story.append(Paragraph(str(i)+'. '+safe(section.get('heading','Topic')),sub))
        story.append(Paragraph('KEY POINTS',style))
        for v in section.get('key_points',[]):story.append(Paragraph('• '+safe(v),style))
        story.append(Paragraph('DETAILS',style))
        for v in section.get('details',[]):story.append(Paragraph('• '+safe(v),style))
        if len(section.get('flow',[]))>1:
            story.append(Paragraph('REMEMBER THE FLOW',style));story.append(Chart(section['flow']));story.append(Spacer(1,12))
    story.append(Paragraph('RECAP',sub));story.append(Paragraph(safe(data.get('recap','')),style))
    def decorate(c,d):
        c.saveState();c.setStrokeColor(HexColor('#e6e2f0'));c.setLineWidth(.4)
        for y in range(87,795,24):c.line(46,y,550,y)
        c.setFillColor(HexColor('#fff1bb'));c.roundRect(46,810,502,19,5,fill=1,stroke=0)
        c.setFillColor(HexColor('#66558e'));c.setFont('Notebook',8);c.drawString(52,815,'SKETCHBOOK NOTES');c.drawRightString(535,34,f'Page {d.page}');c.restoreState()
    doc.build(story,onFirstPage=decorate,onLaterPages=decorate)
    return out.getvalue()

url=st.text_input('Paste YouTube link')
key=st.text_input('OpenAI API key',type='password',help='Your key is used for this session. Do not share it with others.')
interval=st.selectbox('Look at one video frame every', [30,60,120,180,300],index=2,format_func=lambda n:f'{n} seconds')
allowed=st.checkbox('I own or have permission to download and analyze this video')
st.caption('No hardcoded video-duration maximum. The agent transcribes sequentially, but scans selected frames rather than every frame. Service, hardware, access and cost limits still apply.')
if st.button('Generate illustrated PDF',type='primary'):
    try:
        link=normalize(url)
        if not allowed:raise ValueError('Permission confirmation required')
        if not key:raise ValueError('Enter your API key')
        client=OpenAI(api_key=key)
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);msg=st.empty();msg.info('Accessing video...')
            options={'format':'bv*[height<=720]+ba/b[height<=720]/b','outtmpl':str(folder/'video.%(ext)s'),'merge_output_format':'mp4','noplaylist':True,'quiet':True}
            with YoutubeDL(options) as dl:info=dl.extract_info(link,download=True)
            files=[f for f in folder.glob('video.*') if f.suffix in ('.mp4','.mkv','.webm')]
            if not files:raise RuntimeError('Video unavailable')
            video=files[0];length=float(run('ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(video)))
            if not math.isfinite(length) or length<=0:raise ValueError('Cannot read duration')
            notes=[]
            for i in range(math.ceil(length/540)):
                msg.info(f'Listening to chapter {i+1} of {math.ceil(length/540)}')
                audio=folder/'part.mp3'
                run('ffmpeg','-y','-loglevel','error','-ss',str(i*540),'-i',str(video),'-t',str(min(540,length-i*540)),'-vn','-ac','1','-ar','16000','-b:a','32k',str(audio))
                with audio.open('rb') as f: words=client.audio.transcriptions.create(model='gpt-transcribe',file=f).text
                notes.append(ask(client,'Create detailed, accurate time-ordered note points from this lecture transcript. Preserve equations and examples.\n'+words))
            images=[];observations=[]
            for count,t in enumerate(range(0,math.ceil(length),interval)):
                msg.info(f'Examining screen at {t//60} minutes')
                frame=folder/'frame.jpg'
                run('ffmpeg','-y','-loglevel','error','-ss',str(t),'-i',str(video),'-vframes','1','-vf','scale=960:-2',str(frame))
                if frame.exists() and frame.stat().st_size:images.append((t,frame.read_bytes()))
                if len(images)==5:
                    observations.append(ask(client,'Identify educational writing, equations, sketches, chart details and visuals on these frames. Do not invent illegible material.',images));images=[]
            if images:observations.append(ask(client,'Identify factual educational content in these lecture frames.',images))
            msg.info('Integrating visual and spoken content...')
            notes=reduce_notes(client,notes)
            observations=reduce_notes(client,observations)
            instruction='For chemical engineering lectures, explicitly preserve unit operations, apparatus components, reaction mechanisms, equations with units, stepwise derivations, and process safety where present. Use flow for physical processes and mechanism sequences. Do not invent missing technical details. Return a valid JSON object with title, recap and sections. Each section has heading, key_points (array of strings), details (array of strings), and flow (array of strings, 2-6 steps where useful; else empty). Make complete illustrated study notes with real causal flowcharts and memorable key points. Do not fabricate information.'
            result=ask(client,instruction+'\nVideo title: '+info.get('title','Video')+'\nSPOKEN CONTENT:\n'+'\n'.join(notes)+'\nSCREEN OBSERVATIONS:\n'+'\n'.join(observations),limit=6500,json_mode=True)
            data=json.loads(result)
            st.session_state['pdfnotes']=make_pdf(data,link)
            msg.success('The sketchbook PDF is ready')
    except Exception as e:st.error('The video could not be processed. Check video access, permissions, API billing, and cloud resource limits.')
if st.session_state.get('pdfnotes'):
    st.download_button('Download illustrated study notes',st.session_state['pdfnotes'],file_name='sketchbook_notes.pdf',mime='application/pdf')
