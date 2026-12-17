"""Local command-line provisioning and serving; no password in shell arguments."""
import argparse
import getpass
import os
import sqlite3
import sys

from .app import create_app, new_password, validate_profile
from .db import Store, create_account, create_household
from .domain import Invalid

def main():
    p=argparse.ArgumentParser(description="BabyCare Journal M1")
    p.add_argument("--db",default=os.environ.get("BABYCARE_DB","data/babycare.sqlite3"))
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("setup",help="交互式创建家庭与管理员/照料者两个账号")
    server=sub.add_parser("serve",help="启动本地服务")
    server.add_argument("--host",default="127.0.0.1");server.add_argument("--port",type=int,default=8000)
    server.add_argument("--secure-cookie",action="store_true");server.add_argument("--origin",default=None)
    a=p.parse_args()
    if a.command=="setup":
        try:
            name=input("家庭名称: ");child=input("宝宝显示名: ");birth=input("出生日期 YYYY-MM-DD: ");tz=input("家庭时区 [Asia/Shanghai]: ") or "Asia/Shanghai"
            name,child,birth,tz,_=validate_profile(name,child,birth,tz)
            admin_pin=new_password(getpass.getpass("管理员密码（6 位数字）: "))
            if admin_pin!=getpass.getpass("再次输入管理员密码: "):raise Invalid("两次管理员密码不一致")
            caregiver_pin=new_password(getpass.getpass("照料者密码（6 位数字）: "))
            if caregiver_pin!=getpass.getpass("再次输入照料者密码: "):raise Invalid("两次照料者密码不一致")
            store=Store(a.db)
            household=create_household(store,name,tz,child,birth,"admin",admin_pin,"管理员")
            create_account(store,household,"caregiver",caregiver_pin,"照料者","caregiver")
            print("家庭已创建。管理员账号：admin，照料者账号：caregiver；请启动服务并登录。")
        except (Invalid,sqlite3.IntegrityError,KeyboardInterrupt,EOFError) as exc:
            print("创建失败：",str(exc) if isinstance(exc,Invalid) else "输入取消或账号已存在",file=sys.stderr);return 1
    else:
        import uvicorn
        if a.host not in ("127.0.0.1","localhost","::1") and not a.secure_cookie:
            print("警告：非回环地址仅允许可信本地测试。正式部署须 HTTPS 及 --secure-cookie。",file=sys.stderr)
        uvicorn.run(create_app(a.db,a.secure_cookie,a.origin),host=a.host,port=a.port,access_log=False,proxy_headers=False)
    return 0
if __name__=="__main__":raise SystemExit(main())
