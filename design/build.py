from pathlib import Path
from html import escape
import json

ROOT = Path(__file__).parent
BG='#000000'; CARD='#1C1C1E'; FG='#F5F5F7'; MUT='#8E8E93'; GREEN='#F5F5F7'; AMBER='#FF453A'
def rect(x,y,w,h,fill=CARD,r=20,stroke=None):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"'+(f' stroke="{stroke}"' if stroke else '')+'/>'
def text(x,y,s,size=14,fill=FG,weight=400):
    return f'<text x="{x}" y="{y}" fill="{fill}" font-family="Malgun Gothic, 맑은 고딕, Apple SD Gothic Neo, sans-serif" font-size="{size}" font-weight="{weight}">{escape(s)}</text>'
def center(x,y,s,size=14,fill=FG,weight=400):
    return text(x,y,s,size,fill,weight).replace('<text ', '<text text-anchor="middle" dominant-baseline="central" ')
def lines(x,y,ss,size=14,fill=FG,leading=23):
    return ''.join(text(x,y+i*leading,s,size,fill) for i,s in enumerate(ss))
def line(x,y,x2,y2,color='#242426'):
    return f'<path d="M{x} {y} L{x2} {y2}" stroke="{color}" fill="none"/>'
def icon(name,x,y,color=FG):
    paths={'home':'M3 10 12 3 21 10V21H15V14H9V21H3Z','chat':'M21 11A9 9 0 0 1 12 20H4L2 22V12A10 10 0 0 1 21 11Z','book':'M4 3H17L20 6V21H4ZM8 8H15M8 12H16M8 16H13','calendar':'M4 5H20V21H4ZM8 2V8M16 2V8M4 11H20','plus':'M12 4V20M4 12H20','arrow':'M5 12H19M13 6 19 12 13 18','back':'M15 5 8 12 15 19','check':'M5 12 10 17 19 7','mic':'M9 5A3 3 0 0 1 15 5V12A3 3 0 0 1 9 12ZM5 11V12A7 7 0 0 0 19 12V11M12 19V23','save':'M6 3H18V22L12 18 6 22Z','grid':'M4 4H9V9H4ZM15 4H20V9H15ZM4 15H9V20H4ZM15 15H20V20H15Z','menu':'M4 7H20M4 12H16M4 17H20','more':'M5 12H6M11 12H12M17 12H18'}
    return f'<g transform="translate({x} {y})" stroke="{color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="{paths[name]}"/></g>'
SETTING_PATHS={
    'tomorrow':'M5 12H19M13 6L19 12L13 18',
    'reschedule':'M16 5H9A5 5 0 0 0 9 15H19M14 10L19 15L14 20',
    'archive':'M4 4H20V8H4ZM6 8V20H18V8M10 12H14',
    'routine':'M19 8A8 8 0 1 0 20 12M8 11L12 15L20 5',
    'clock':'M20 12A8 8 0 1 1 4 12A8 8 0 1 1 20 12ZM12 7V12H16',
    'timer':'M19 13A7 7 0 1 1 5 13A7 7 0 1 1 19 13ZM12 10V13L15 15M9 3H15M12 3V6',
    'subtasks':'M4 6H6M10 6H20M4 12H6M10 12H20M4 18H6M10 18H20',
    'memo':'M6 3H18V21H6ZM9 8H15M9 12H15M9 16H15',
    'info':'M12 5V5.1M12 10V19',
    'close':'M6 6L18 18M18 6L6 18',
}
# Normalize each path's painted bounds to the center of its shared 24 × 24 viewport.
SETTING_OFFSETS={'reschedule':(0.5,-0.5),'routine':(0,0),'timer':(0,0.5)}
def setting_icon(name,cx,cy,size=18,color=FG):
    dx,dy=SETTING_OFFSETS.get(name,(0,0))
    return f'<svg data-setting-icon="{name}" x="{cx-size/2}" y="{cy-size/2}" width="{size}" height="{size}" viewBox="0 0 24 24"><path transform="translate({dx} {dy})" d="{SETTING_PATHS[name]}" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
def chip(x,y,w,s,fill=CARD,color=MUT):
    return rect(x,y,w,28,fill,14)+text(x+12,y+19,s,11,color,500)
def button(x,y,w,s,fill=GREEN,color=BG):
    return rect(x,y,w,48,fill,16)+center(x+w/2,y+24,s,14,color,600)
def status():
    return text(24,29,'9:41',13,FG,600)+text(298,29,'▥  ▰  100',11,FG,500)
def header(title,sub=None):
    return icon('back',22,61)+text(60,80,title,17,FG,600)
def nav(active=0):
    s=rect(55,750,280,65,'#1C1C1E',33)
    for i,(ic,label) in enumerate([('home','홈'),('calendar','일정'),('book','입금')]):
        x=88+i*94
        s+=icon(ic,x,761,FG if i==active else MUT)+center(x+12,795,label,10,FG if i==active else MUT,500)
    return s
def composer(y=676,placeholder='메시지'):
    return rect(20,y,350,54,'#1C1C1E',27)+text(40,y+33,placeholder,15,MUT)+icon('mic',332,y+15,FG)
def shell(content):
    return '<svg xmlns="http://www.w3.org/2000/svg" width="390" height="844" viewBox="0 0 390 844"><title>JARVIS</title>'+rect(0,0,390,844,BG,36)+status()+content+rect(139,831,112,4,'#D1D1D6',2)+'</svg>'
def checkbox(x,y,label):
    return rect(x,y,20,20,'none',6,'#636366')+text(x+34,y+16,label,15,FG)
def week(y):
    s=''
    for i,(d,n) in enumerate(zip(['월','화','수','목','금','토','일'],['30','1','2','3','4','5','6'])):
        cx=42+i*51
        s+=center(cx,y,d,11,MUT)
        if i==5:s+=rect(cx-18,y+17,36,36,FG,18)
        s+=center(cx,y+35,n,17,BG if i==5 else FG,600 if i==5 else 400)
        if i in [2,4]:s+=rect(cx-2,y+58,4,4,'#636366',2)
    return s

screens={}
s=text(24,86,'Jarvis',30,FG,600)+icon('menu',340,63,MUT)+text(24,120,'12월 5일 토요일',13,MUT)+week(164)
s+=text(24,285,'오늘',19,FG,600)+text(24,332,'14:00',13,MUT)+line(82,314,82,351,'#636366')+text(99,331,'거래처 미팅',16,FG,500)+text(99,354,'사무실',12,MUT)
s+=line(24,391,366,391)+text(24,430,'할 일',19,FG,600)+checkbox(25,461,'견적서 검토')+line(59,500,366,500)+checkbox(25,520,'거래처 자료 전달')
s+=composer()+nav(0);screens['01-home']=('홈',shell(s))

s=icon('menu',24,61)+text(166,80,'자비스',17,FG,600)+icon('save',341,61,MUT)
s+=rect(103,149,263,77,CARD,25)+lines(122,180,['OO상사 입금 확인할 때까지','입금 목록에 남겨줘.'],15,FG,25)
s+=lines(24,285,['입금 체크리스트에 추가했어요.','완료로 체크할 때까지 남겨둘게요.'],16,FG,29)
s+=line(24,385,366,385)+checkbox(25,411,'OO상사 입금 확인')
s+=rect(172,520,194,52,CARD,25)+text(191,553,'이 대화 저장해줘.',15,FG)
s+=text(24,624,'대화 기록에 저장할게요.',16,FG)+composer(754,'메시지');screens['02-chat']=('대화',shell(s))

base=screens['02-chat'][1].rsplit('</svg>',1)[0]
s=rect(0,0,390,844,'#000000',36).replace('fill="#000000"','fill="#000000" fill-opacity="0.6"')
s+=rect(0,466,390,378,'#1C1C1E',32)+rect(173,478,44,4,'#48484A',2)+text(24,530,'대화 저장',22,FG,600)+text(24,568,'제목',12,MUT)+rect(20,584,350,54,'#2C2C2E',18)+text(36,617,'OO상사 입금 확인',16,FG)
s+=button(20,680,350,'저장',FG,BG)+text(179,778,'취소',14,MUT);screens['03-save']=('대화 저장',base+s+'</svg>')

s=text(24,94,'입금',30,FG,600)+icon('plus',341,69,MUT)+text(24,146,'받을 금액',12,MUT)+text(24,183,'₩3,750,000',27,FG,600)+text(292,232,'거래내역 ›',13,MUT)
for y,name,detail,amount in [(280,'OO상사','PC 납품 · 12.10 예정','₩2,450,000'),(382,'한빛디자인','유지보수 · 12.12 예정','₩1,300,000')]:
    s+=checkbox(25,y,name)+text(59,y+43,detail,12,MUT)+text(249,y+16,amount,14,FG,500)+line(59,y+72,366,y+72)
s+=nav(2);screens['04-deposits']=('입금 체크리스트',shell(s))

s=header('거래내역')+text(24,145,'전체',14,FG,600)+text(101,145,'미입금',14,MUT)+text(199,145,'입금 완료',14,MUT)+line(24,164,54,164,FG)+text(24,207,'2026년 12월',12,MUT)
for y,name,detail,amount,state in [(244,'OO상사','PC 납품 · 12.10 예정','₩2,450,000','미입금'),(346,'한빛디자인','유지보수 · 12.12 예정','₩1,300,000','미입금'),(448,'성진테크','장비 설치 · 12.04 입금','₩820,000','입금 완료')]:
    s+=text(24,y,name,16,FG,500)+text(249,y,amount,14,FG)+text(24,y+29,detail,12,MUT)+text(294,y+29,state,11,MUT)+line(24,y+57,366,y+57)
s+=nav(2);screens['07-transactions']=('거래내역',shell(s))

s=rect(0,0,390,844,'#161618',36)+status()+icon('menu',24,63,MUT)+text(64,82,'Jarvis',18,FG,600)
s+=icon('home',24,126)+text(65,145,'홈',18,FG)+icon('calendar',24,184)+text(65,203,'일정',18,FG)+icon('book',24,242)+text(65,261,'입금',18,FG)
s+=rect(20,300,350,46,'#252527',16)+text(35,329,'대화 검색',14,MUT)+text(24,375,'저장한 대화',12,MUT)
for y,title in [(419,'OO상사 입금 확인'),(475,'사무실 PC 견적'),(531,'거래처 미팅 일정')]:s+=text(24,y,title,16,FG)
s+=button(20,744,350,'새 대화',CARD,FG);screens['08-history']=('대화 기록 메뉴',shell(s))

s=text(24,96,'12월',32,FG,600)+icon('back',294,75,MUT)+icon('arrow',341,75,MUT)
for i,d in enumerate(['일','월','화','수','목','금','토']):s+=center(42+i*51,146,d,12,MUT)
s+=line(24,170,366,170)
for n in range(1,32):
    k=n+1;col=k%7;row=k//7;cx=42+col*51;cy=198+row*38
    if n==5:s+=rect(cx-19,cy-19,38,38,'#FF453A',19)
    s+=center(cx,cy,str(n),17,FG,500)
    if n in [5,9,10,24,25]:s+=rect(cx-2,cy+16,4,4,'#636366',2)
s+=line(24,416,366,416)+text(24,452,'12월 5일 토요일',16,FG,600)
s+=text(24,491,'14:00',12,MUT)+text(91,491,'거래처 미팅',15,FG)+line(24,518,366,518)
s+=text(24,555,'할 일',16,FG,600)+icon('plus',341,536,MUT)+checkbox(25,581,'견적서 검토')+line(59,620,366,620)+checkbox(25,639,'거래처 자료 전달')+nav(1);screens['05-calendar']=('일정 · 할 일',shell(s))

s=header('견적')+text(24,152,'사무실 PC',27,FG,600)+text(24,184,'OO상사',13,MUT)
for y,title,detail,amount in [(244,'RTX 5070 VENTUS','2개 × ₩812,000','₩1,624,000'),(337,'DDR5 32GB','2개 × ₩198,000','₩396,000'),(430,'850W 80+ Gold','1개 × ₩135,000','₩135,000')]:
    s+=text(24,y,title,16,FG,500)+text(24,y+28,detail,12,MUT)+text(264,y+28,amount,13,FG)+line(24,y+51,366,y+51)
s+=text(24,525,'컴퓨존 · 12.05 14:20 기준',11,MUT)+text(24,585,'부가세 포함',13,MUT)+text(24,626,'₩2,370,500',30,FG,600)+button(20,711,350,'승인',FG,BG)+text(181,799,'수정',14,MUT);screens['06-quote']=('견적',shell(s))

base=screens['05-calendar'][1].rsplit('</svg>',1)[0]
s=rect(0,0,390,844,'#000',36).replace('fill="#000"','fill="#000" fill-opacity="0.65"')
s+=rect(0,262,390,582,'#262626',32)+rect(173,273,44,4,'#636366',2)+text(24,315,'견적서 검토',19,FG,600)+setting_icon('close',350,306,22,MUT)
settings=[('tomorrow','내일 하기','#6B68F5'),('reschedule','다른 날 하기','#6B68F5'),('archive','보관함으로 이동','#6B68F5'),('routine','루틴 등록하기','#6B68F5'),('clock','시간 알림','#E459DE'),('timer','타이머 열기','#E459DE'),('subtasks','하위 할 일','#38A38F'),('memo','메모','#F5CD35'),('info','정보 보기','#3A3A3C')]
for i,(symbol,label,color) in enumerate(settings):
    x=24+(i%2)*182;y=357+(i//2)*72
    s+=rect(x,y,30,30,color,15)+setting_icon(symbol,x+15,y+15)+text(x+42,y+21,label,13,FG)
s+=rect(24,742,166,56,'#343434',18)+center(107,770,'수정하기',15,FG)+rect(200,742,166,56,'#343434',18)+center(283,770,'삭제하기',15,'#FF5C5C')
screens['09-task-settings']=('할 일 설정',base+s+'</svg>')

# Remove obsolete standalone task and calendar screens from the prior revision.
for old in ['05-tasks.svg','06-calendar.svg','07-quote.svg','04-records.svg']:
    p=ROOT/'screens'/old
    if p.exists():p.unlink()
ordered=sorted(screens.items())
for key,(_,svg) in ordered:(ROOT/'screens'/f'{key}.svg').write_text(svg)
overview=rect(0,0,1380,2890,'#111113',0)+text(48,68,'JARVIS',24,FG,600)+text(48,100,'UI 04   /   Malgun Gothic   /   390 × 844',13,MUT)
for i,(key,(title,svg)) in enumerate(ordered):
    x=48+i%3*444;y=166+i//3*914
    overview+=text(x,y-20,title,14,MUT)+f'<g transform="translate({x} {y})">'+svg.split('>',1)[1].rsplit('</svg>',1)[0]+'</g>'
(ROOT/'jarvis-design-board.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="1380" height="2890" viewBox="0 0 1380 2890">'+overview+'</svg>')
data={k:{'title':v[0],'svg':v[1]} for k,v in ordered}
html=(ROOT/'preview-template.html').read_text().replace('__DATA__',json.dumps(data,ensure_ascii=False)).replace('__SCRIPT__',(ROOT/'preview.js').read_text())
(ROOT/'preview.html').write_text(html)
print(f'Built {len(screens)} screens with centered calendar, deposits, transactions, and conversation drawer.')
