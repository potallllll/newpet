"""Login helpers for synthetic contract tests. All credentials come from real HTTP endpoints."""
def exchange(api,name):
    return api("exchangeWeChat","POST","/auth/wechat/exchange",audience="customer",body={"wx_login_code":"local-"+name})

def select_context(api,state,requested):
    if requested=="staff" and state.get("context",{}).get("staff_context"):
        return api("switchSessionContext","POST","/auth/session/switch",audience="customer",
                   token=state["access_token"],body={"target_context":"staff"}),"staff"
    return state,"customer"

def identity(api,name,target,phone=None):
    state=exchange(api,name)
    if state["state"]=="wechat_authenticated":
        state=api("verifyWeChatPhone","POST","/auth/wechat/phone",audience="customer",token=state["access_token"],
                  body={"wx_phone_code":"local-"+(phone or name)+"-phone"})
    assert state["state"]=="authenticated"
    state,scope=select_context(api,state,target)
    return {"audience":scope,"token":state["access_token"]}
