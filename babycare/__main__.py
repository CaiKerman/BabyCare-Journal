"""Local command-line provisioning and serving; no password in shell arguments."""
import argparse
import getpass
import os
import sqlite3
import sys

from .app import create_app, new_password, username_val, validate_profile
from .db import Store, create_household
from .domain import Invalid,textval

def main():
    p=argparse.ArgumentParser(description="BabyCare Journal M1")
    p.add_argument("--db",default=os.environ.get("BABYCARE_DB","data/babycare.sqlite3"))
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("setup",help="交互式创建家庭与管理员")
    server=sub.add_parser("serve",help="启动本地服务")
    server.add_argument("--host",default="127.0.0.1");server.add_argument("--port",type=int,default=8000)
    server.add_argument("--secure-cookie",action="store_true");server.add_argument("--origin",default=None)
    a=p.parse_args()
    if a.command=="setup":
        try:
            name=input("家庭名称: ");child=input("宝宝显示名: ");birth=input("出生日期 YYYY-MM-DD: ");tz=input("家庭时区 [Asia/Shanghai]: ") or "Asia/Shanghai"
            name,child,birth,tz,_=validate_profile(name,child,birth,tz)
            user=username_val(input("管理员用户名: "));display=textval(input("管理员显示名: "),"显示名",60,True)
            password=new_password(getpass.getpass("管理员密码（至少10位）: "))
            if password!=getpass.getpass("再次输入: "):raise Invalid("两次密码不一致")
            create_household(Store(a.db),name,tz,child,birth,user,password,display)
            print("家庭已创建。请启动服务并登录。")
        except (Invalid,sqlite3.IntegrityError,KeyboardInterrupt,EOFError) as exc:
            print("创建失败：",str(exc) if isinstance(exc,Invalid) else "输入取消或用户名冲突",file=sys.stderr);return 1
    else:
        import uvicorn
        if a.host not in ("127.0.0.1","localhost","::1") and not a.secure_cookie:
            print("警告：非回环地址仅允许可信本地测试。正式部署须 HTTPS 及 --secure-cookie。",file=sys.stderr)
        uvicorn.run(create_app(a.db,a.secure_cookie,a.origin),host=a.host,port=a.port,access_log=False,proxy_headers=False)
    return 0
if __name__=="__main__":raise SystemExit(main())
