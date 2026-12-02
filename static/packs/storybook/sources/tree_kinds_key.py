import numpy as np, glob, os
from PIL import Image
LO,HI=38,78
for f in sorted(glob.glob('originals/*.jpg')):
    n=os.path.basename(f)[:-4]
    im=np.asarray(Image.open(f).convert('RGB')).astype(np.float32)
    bg=np.median(np.concatenate([im[:40,:40].reshape(-1,3),im[:40,-40:].reshape(-1,3),im[-40:,:40].reshape(-1,3),im[-40:,-40:].reshape(-1,3)]),axis=0)
    bgd=bg[2]-bg[1]
    a0=1-(im[...,2]-im[...,1])/bgd
    d=np.sqrt(((im-bg)**2).sum(2))
    a=np.clip((a0-0.06)/0.8,0,1)
    a=np.where(d<18,0,a)
    af=np.maximum(a,1e-3)[...,None]
    c=(im-(1-a[...,None])*bg)/af
    c=np.clip(c,0,255)
    # despill: where partially transparent, limit magenta (R,B over G)
    m=(a<0.98)[...,None]
    g=c[...,1:2]
    spill=np.clip(c[...,2:3]-g,0,255)
    c2=c.copy(); c2[...,2:3]-=spill; c2[...,0:1]-=np.clip(spill-20,0,255)*0.5
    c=np.where(m,np.clip(c2,0,255),c)
    e=(a<0.97)[...,None]
    c=np.where(e,np.concatenate([np.minimum(c[...,0:1],c[...,1:2]+32),c[...,1:2],np.minimum(c[...,2:3],c[...,1:2])],axis=2),c)
    R,G,B=c[...,0],c[...,1],c[...,2]
    pink=(B>G-2)&(R-G>20)
    k=np.clip((B-G+6)/20,0,1)*np.clip((R-G-15)/25,0,1)
    k=np.where(pink,np.maximum(k,0.6),0)
    c[...,0]=R-(R-G)*0.75*k
    c[...,2]=B-np.maximum(B-G,0)*k
    out=np.dstack([c,a*255]).astype(np.uint8)
    img=Image.fromarray(out,'RGBA').resize((512,512),Image.LANCZOS)
    img.save(f'out/tree_{n}.png',optimize=True)
    print(n,bg.astype(int),round(float((a>0.5).mean()),3))
