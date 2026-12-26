"""Dummy app at 1600x900, several screens."""
import random
from PIL import Image, ImageDraw, ImageFont
def font(s): return ImageFont.load_default(size=s)
W,H=1600,900
NAMES=["Paper cups","Desk lamps","Blue notebook","Stapler","Tape","Folder","Marker","Chair mat","Whiteboard","Clock"]
def base(section, clock="09:41"):
    im=Image.new("RGB",(W,H),"#f8fafc"); d=ImageDraw.Draw(im)
    d.rectangle((0,0,W,56),fill="#0f3d4c"); d.text((20,14),"Acme Orders",fill="white",font=font(24))
    d.text((W-110,16),clock,fill="white",font=font(20))
    d.rectangle((0,56,200,H),fill="#e7eef0")
    for i,n in enumerate(["Home","Orders","Customers","Items","Reports","Settings"]):
        if n==section: d.rectangle((0,90+i*48,200,130+i*48),fill="#0f766e")
        d.text((24,98+i*48),n,fill="white" if n==section else "#0f172a",font=font(18))
    d.text((230,76),section,fill="#0f172a",font=font(28))
    return im,d
def table(section,seed,clock="09:41",rows=14):
    im,d=base(section,clock); r=random.Random(seed)
    d.rectangle((230,130,1560,166),fill="#cbd5e1")
    for i,c in enumerate(["Number","Item","Qty","Status","Owner"]): d.text((244+i*260,138),c,fill="#0f172a",font=font(17))
    for k in range(rows):
        y=166+k*44; d.line((230,y+44,1560,y+44),fill="#cbd5e1")
        for i,c in enumerate([f"AO-{r.randint(1000,9999)}",r.choice(NAMES),str(r.randint(1,99)),r.choice(["Ready","Packing","Held"]),r.choice(["Jordan","Maple","Robin","Casey"])]):
            d.text((244+i*260,y+12),c,fill="#334155",font=font(16))
    return im
def form(section,labels,values=(),clock="09:41",button="Save"):
    im,d=base(section,clock)
    for i,l in enumerate(labels):
        x=230+(i%2)*640; y=150+(i//2)*96
        d.text((x,y),l,fill="#334155",font=font(16)); d.rounded_rectangle((x,y+24,x+560,y+66),6,outline="#64748b",width=2,fill="white")
        if i<len(values): d.text((x+12,y+34),values[i],fill="#0f172a",font=font(17))
    d.rounded_rectangle((230,780,390,826),8,fill="#0f766e"); d.text((268,790),button,fill="white",font=font(18))
    return im
def dash(seed,clock="09:41"):
    im,d=base("Home",clock); r=random.Random(seed)
    for i in range(3):
        x=230+i*450; d.rounded_rectangle((x,140,x+420,300),10,fill="white",outline="#cbd5e1"); d.text((x+20,160),["Open","Late","Shipped"][i],fill="#334155",font=font(18)); d.text((x+20,200),str(r.randint(10,999)),fill="#0f172a",font=font(48))
    for i in range(12):
        h=r.randint(40,400); d.rectangle((250+i*108,840-h,320+i*108,840),fill="#1d4ed8")
    return im
def dialog(under):
    im=under.copy(); im=Image.blend(im,Image.new("RGB",im.size,"black"),.45); d=ImageDraw.Draw(im)
    d.rounded_rectangle((500,280,1100,600),12,fill="white"); d.text((530,310),"Delete this order?",fill="#0f172a",font=font(26)); d.text((530,370),"The order is removed from the practice desk.",fill="#334155",font=font(17))
    d.rounded_rectangle((930,530,1070,576),8,fill="#b91c1c"); d.text((960,540),"Delete",fill="white",font=font(18)); return im
L1=["Customer","Item","Quantity","Deliver by","Desk","Notes","Reference","Cost code"]
L2=["Name","Email","Phone","Team"]
def all_screens(clock="09:41"):
    return {"orders":table("Orders",1,clock),"orders_other_rows":table("Orders",2,clock),"customers":table("Customers",3,clock),"items6":table("Items",4,clock,6),
     "form_empty":form("Orders",L1,(),clock),"form_filled":form("Orders",L1,["Jordan Hale","Blue notebook","3"],clock),"form_full":form("Orders",L1,["Jordan Hale","Blue notebook","3","Friday","Desk 4","Leave at the door","R-88","C-12"],clock),
     "cust_form":form("Customers",L2,["Robin Lake","robin@example.test"],clock),"dash":dash(5,clock),"dash2":dash(6,clock),"dialog":dialog(table("Orders",1,clock))}
