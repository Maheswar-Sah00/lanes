import json,re,subprocess,sys,datetime as d,collections
repo,prsf=sys.argv[1],sys.argv[2]
prs={p['number']:p for p in json.load(open(prsf))}
f=lambda s:d.datetime.fromisoformat(s.replace('Z','+00:00'))
log=subprocess.run(['git','-C',repo,'log','--first-parent','main','--format=%H%x09%s'],capture_output=True,text=True,encoding='utf-8').stdout.splitlines()
DEF=re.compile(r'^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+|const\s+|unsafe\s+)*(fn|struct|enum|trait|type|mod|const|static|macro_rules!)\s+([A-Za-z_][A-Za-z0-9_]*)')
TOK=re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
info={}
for line in log:
    h,s=line.split('\t',1); m=re.search(r'\(#(\d+)\)\s*$',s)
    if not m or int(m.group(1)) not in prs: continue
    n=int(m.group(1))
    diff=subprocess.run(['git','-C',repo,'show','-U0','--format=','--',"*.rs"],capture_output=True,text=True,encoding='utf-8',errors='replace',input=None) if False else subprocess.run(['git','-C',repo,'show','-U0','--format=',h,'--','*.rs'],capture_output=True,text=True,encoding='utf-8',errors='replace').stdout
    rem=collections.defaultdict(set); add=collections.defaultdict(set); addtok=set(); remtok=set(); files=set()
    cur=None
    for L in diff.splitlines():
        if L.startswith('+++ '): cur=L[6:] if L!='+++ /dev/null' else cur; files.add(cur); continue
        if L.startswith('--- '):
            if L!='--- /dev/null': cur=L[6:]; files.add(cur)
            continue
        if L.startswith('-'):
            t=L[1:]; mm=DEF.match(t)
            if mm: rem[mm.group(2)].add(cur)
            if not t.strip().startswith('//'): remtok|=set(TOK.findall(t))
        elif L.startswith('+'):
            t=L[1:]; mm=DEF.match(t)
            if mm: add[mm.group(2)].add(cur)
            if not t.strip().startswith('//'): addtok|=set(TOK.findall(t))
    gone={x for x in rem if x not in add and len(x)>3}          # def removed/renamed, not re-added anywhere
    moved={x for x in rem if x in add and rem[x]!=add[x] and len(x)>3}  # def moved between files
    newref=addtok-remtok
    info[n]=dict(gone=gone,moved=moved,newref=newref,files=files,c=f(prs[n]['createdAt']),m=f(prs[n]['mergedAt']))
ks=sorted(info); pairs=sym=fil=0; flagged=[]
for i,a in enumerate(ks):
    A=info[a]
    for b in ks[i+1:]:
        B=info[b]
        if not (A['c']<B['m'] and B['c']<A['m']): continue
        pairs+=1
        if A['files']&B['files']: fil+=1
        hit=[]
        for X,Y,xa,yb in ((A,B,a,b),(B,A,b,a)):
            # X changed def, Y (merged after X? either order) adds new ref
            for s in (X['gone']|X['moved'])&Y['newref']:
                if s in Y['gone'] or s in Y['moved']: continue
                hit.append((xa,yb,s,'gone' if s in X['gone'] else 'moved'))
        if hit: sym+=1; flagged.append(hit)
print('PRs with .rs diffs',len(info),'concurrent pairs',pairs,'same-file pairs',fil,'symbol-flagged pairs',sym)
want={(150,132),(1095,1100),(1155,1030)}
for h in flagged:
    for x in h:
        if (x[0],x[1]) in want: print('RECALL',x)
import collections as C
print('top flagged symbols',C.Counter(x[2] for h in flagged for x in h).most_common(15))
dc=json.load(open('defcount.json'))
def strong(s,kind):
    if s in ('tests','test','common','main','new','default','from','into','drop'): return False
    if s[0].isupper(): return dc.get(s,0)<=1
    return dc.get(s,0)<=1 and len(s)>5
strong_pairs=[h for h in flagged if any(strong(x[2],x[3]) for x in h)]
print('strong-flagged pairs',len(strong_pairs))
for h in strong_pairs:
    for x in h:
        if (x[0],x[1]) in want and strong(x[2],x[3]): print('STRONG RECALL',x)
print('sample',[ [x for x in h if strong(x[2],x[3])][0] for h in strong_pairs[:25]])
