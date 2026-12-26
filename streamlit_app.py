import re,io,json
from urllib.parse import urlparse,parse_qs
import streamlit as st
from google import genai
from youtube_transcript_api import YouTubeTranscriptApi
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer
from reportlab.lib.styles import getSampleStyleSheet
from xml.sax.saxutils import escape

st.set_page_config(page_title='Sketchbook Notes - Gemini',page_icon='📒')
st.title('📒 Sketchbook AI Notes | Gemini Free Tier')
st.info('Uses available YouTube captions, not video frames. Free-tier quotas apply. Some captions are inaccessible from cloud hosts.')
url=st.text_input('YouTube video link')
key=st.text_input('Google AI Studio API key',type='password')
model=st.text_input('Model (choose a free-tier model in AI Studio)',value='gemini-2.5-flash-lite')
mode=st.radio('Transcript source',['Paste transcript (recommended on cloud)','Upload TXT/SRT/VTT captions','Try automatic YouTube captions'],index=0)
pasted=st.text_area('Paste video transcript here',height=220) if mode.startswith('Paste') else ''
uploaded=st.file_uploader('Upload transcript file',type=['txt','srt','vtt']) if mode.startswith('Upload') else None

def get_id(u):
 p=urlparse(u)
 if p.scheme!='https' or p.hostname not in ('youtu.be','youtube.com','www.youtube.com','m.youtube.com'):raise ValueError('Invalid YouTube URL')
 v=p.path.strip('/') if p.hostname=='youtu.be' else (parse_qs(p.query).get('v',[''])[0] if p.path=='/watch' else p.path.strip('/').split('/')[-1])
 if not re.fullmatch(r'[A-Za-z0-9_-]{11}',v):raise ValueError('Invalid video ID')
 return v

def call(client,prompt):
 r=client.models.generate_content(model=model,contents=prompt)
 if not r.text:raise ValueError('No Gemini output')
 return r.text

def make_pdf(data):
 b=io.BytesIO();doc=SimpleDocTemplate(b);styles=getSampleStyleSheet();story=[]
 story.append(Paragraph(escape(str(data.get('title','Study Notes'))),styles['Title']))
 for section in data.get('sections',[]):
  story.append(Paragraph(escape(str(section.get('heading','Topic'))),styles['Heading2']))
  for x in section.get('points',[]):story.append(Paragraph('• '+escape(str(x)),styles['BodyText']));story.append(Spacer(1,7))
  flow=section.get('flow',[])
  if len(flow)>1:story.append(Paragraph('Process flow: '+ ' → '.join(escape(str(x)) for x in flow),styles['BodyText']))
 story.append(Paragraph('Recap',styles['Heading2']))
 story.append(Paragraph(escape(str(data.get('recap',''))),styles['BodyText']))
 doc.build(story);return b.getvalue()

stage='starting'
if st.button('Generate PDF notes',type='primary'):
 try:
  stage='reading transcript'
  if not key:raise ValueError('Gemini key required')
  if mode.startswith('Paste'):
   text=pasted.strip()
   if len(text)<80:raise ValueError('Paste at least 80 characters of transcript text.')
  elif mode.startswith('Upload'):
   if uploaded is None:raise ValueError('Upload a TXT, SRT or VTT transcript.')
   if uploaded.size>5_000_000:raise ValueError('Transcript file is too large (5 MB max).')
   text=uploaded.getvalue().decode('utf-8-sig',errors='replace')
   text=re.sub(r'(?m)^\s*(?:\d+|WEBVTT)\s*$', '', text)
   text=re.sub(r'(?m)^\s*\d{2}:\d{2}:\d{2}[,.]\d+\s*-->.*$', '', text)
  else:
   vid=get_id(url)
   stage='retrieving YouTube captions'
   with st.spinner('Reading captions...'):
    api=YouTubeTranscriptApi()
    try:segments=api.fetch(vid,languages=['en','hi'])
    except Exception:segments=next(iter(api.list(vid))).fetch()
    text=' '.join(s.text for s in segments)
  if not text.strip():raise ValueError('Transcript is empty.')
  stage='connecting to Gemini'
  client=genai.Client(api_key=key)
  summaries=[]
  stage='generating Gemini notes'
  with st.spinner('Making study notes...'):
   for start in range(0,len(text),10000):
    summaries.append(call(client,'Summarize this lecture excerpt thoroughly, preserving equations, definitions, examples, derivations and units. Do not invent.\n'+text[start:start+10000]))
   while len(summaries)>5:
    summaries=[call(client,'Consolidate these chronological lecture notes faithfully:\n'+'\n'.join(summaries[i:i+4])) for i in range(0,len(summaries),4)]
   prompt='Return ONLY valid JSON with title (string), recap (string), sections (array of objects with heading string, points array of detailed strings, flow array of short ordered steps when meaningful, otherwise empty). Preserve technical chemical engineering information. Do not invent. Notes:\n'+'\n'.join(summaries)
   answer=call(client,prompt).strip()
   answer=re.sub(r'^```(?:json)?\s*|\s*```$','',answer).strip()
   stage='parsing AI output'
   data=json.loads(answer)
   stage='building PDF'
   st.session_state['notes_pdf']=make_pdf(data)
  st.success('PDF generated')
 except Exception as exc:
  kind=type(exc).__name__
  message=str(exc).replace(key,'[REDACTED]') if key else str(exc)
  st.error(f'Failed during {stage}: {kind}')
  st.code(message[:1600],language='text')
  if stage=='retrieving YouTube captions':st.info('YouTube blocked the cloud server. Select Paste transcript or Upload captions above instead.')
  st.caption('Do not share your API key or private video details when reporting this error.')
if st.session_state.get('notes_pdf'):
 st.download_button('Download PDF',st.session_state['notes_pdf'],file_name='sketchbook_notes.pdf',mime='application/pdf')
