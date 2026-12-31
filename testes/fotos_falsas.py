"""Fotos de folhas feitas no computador, com os cantos conhecidos: mesa, sombra, luz amarela, ruído e perspectiva."""
import math,random
import numpy as np, pymupdf
from PIL import Image, ImageDraw, ImageFilter
def pagina(k=0, w=1240, h=1754, texto=True):
    d=pymupdf.open(); p=d.new_page(width=595,height=842)
    if texto:
        for i in range(34): p.insert_text((60,90+i*20),f"Linha {i+1} do documento numero {k}: o cachorro caramelo leu o contrato inteiro ontem.",fontsize=11)
        p.insert_text((60,60),f"Relatorio {k}",fontsize=22); p.draw_rect((400,700,520,790),color=(.1,.2,.7),fill=(.2,.4,.9))
    m=p.get_pixmap(matrix=pymupdf.Matrix(w/595,h/842)); return Image.frombytes("RGB",(m.width,m.height),m.samples)
def mesa(tipo,W,H,r):
    n=np.random.default_rng(r)
    if tipo=="madeira":
        y=np.linspace(0,60,H)[:,None]+n.normal(0,.6,(H,1)); g=(np.sin(y)+np.sin(y*2.7))*9; a=np.array([120,82,50])[None,None]+g[...,None]+n.normal(0,5,(H,W,1)); a=np.broadcast_to(a,(H,W,3))
    elif tipo=="escura": a=np.array([48,50,56])+n.normal(0,4,(H,W,3))
    elif tipo=="clara": a=np.array([196,192,184])+n.normal(0,4,(H,W,3))
    elif tipo=="xadrez":
        c=((np.arange(H)[:,None]//90+np.arange(W)[None]//90)%2)[...,None]; a=np.where(c,[150,60,60],[200,190,175])+n.normal(0,4,(H,W,3))
    else: a=np.array([110,125,120])+n.normal(0,4,(H,W,3))
    return Image.fromarray(np.clip(a,0,255).astype(np.uint8))
def coef(dst,src):
    A=[];B=[]
    for (x,y),(u,v) in zip(dst,src): A+=[[x,y,1,0,0,0,-u*x,-u*y],[0,0,0,x,y,1,-v*x,-v*y]];B+=[u,v]
    return np.linalg.solve(np.array(A,float),np.array(B,float))
def foto(tipo="madeira",W=1500,H=2000,semente=0,inclina=.08,gira=6,sombra=.45,cheio=.8,pag=None):
    """(imagem, cantos em frações)"""
    r=random.Random(semente); pag=pag or pagina(semente); pw,ph=pag.size
    f=1.1*max(W,H); ax,ay,az=(math.radians(r.uniform(-1,1)*x) for x in (inclina*300,inclina*200,gira))
    Rx=np.array([[1,0,0],[0,math.cos(ax),-math.sin(ax)],[0,math.sin(ax),math.cos(ax)]]);Ry=np.array([[math.cos(ay),0,math.sin(ay)],[0,1,0],[-math.sin(ay),0,math.cos(ay)]]);Rz=np.array([[math.cos(az),-math.sin(az),0],[math.sin(az),math.cos(az),0],[0,0,1]])
    P=np.array([[-pw/2,-ph/2,0],[pw/2,-ph/2,0],[pw/2,ph/2,0],[-pw/2,ph/2,0]])@(Rx@Ry@Rz).T
    z=f*max(pw/W,ph/H)/cheio; q=[(f*x/(zz+z)+W/2,f*y/(zz+z)+H/2) for x,y,zz in P]
    S=2; fundo=mesa(tipo,W,H,semente); c=coef(q,[(0,0),(pw,0),(pw,ph),(0,ph)])
    folha=pag.transform((W,H),Image.PERSPECTIVE,c,Image.BICUBIC); m=Image.new("L",(W*S,H*S)); ImageDraw.Draw(m).polygon([(x*S,y*S) for x,y in q],fill=255); m=m.resize((W,H),Image.LANCZOS)
    fundo.paste(folha,(0,0),m); a=np.asarray(fundo).astype(np.float32)
    yy,xx=np.mgrid[0:H,0:W]; l=1-sombra*np.clip((xx/W*r.uniform(-1,1)+yy/H*r.uniform(-1,1)+.2),0,1); a*=l[...,None]*np.array([1,.96,.86])
    a+=np.random.default_rng(semente).normal(0,4,a.shape); im=Image.fromarray(np.clip(a,0,255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(.8))
    return im,[(x/W,y/H) for x,y in q]
def q(im):
    from PySide6.QtGui import QImage
    b=im.convert("RGB").tobytes(); return QImage(b,im.width,im.height,im.width*3,QImage.Format_RGB888).copy()
