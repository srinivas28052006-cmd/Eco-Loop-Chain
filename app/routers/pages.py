from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app import config

router = APIRouter()
templates = Jinja2Templates(directory=str(config.BASE_DIR / "templates"))

ROLE_HOME = {"generator": "/generator", "manufacturer": "/manufacturer", "collector": "/collector", "admin": "/admin"}


def render(req: Request, name: str, **ctx):
    role = req.cookies.get("role")
    org = req.cookies.get("org_id", "")
    return templates.TemplateResponse(req, name, {"role": role, "org_id": org, "page": name.split(".")[0], **ctx})


@router.get("/", response_class=HTMLResponse)
def index(req: Request):
    return render(req, "index.html")


@router.get("/home")
def home(req: Request):
    return RedirectResponse(ROLE_HOME.get(req.cookies.get("role"), "/"))


for _p in ("generator", "manufacturer", "collector", "map", "approvals", "twin", "admin", "copilot"):
    def _make(p):
        def view(req: Request):
            return render(req, f"{p}.html")
        view.__name__ = f"page_{p}"
        return view
    router.add_api_route(f"/{_p}", _make(_p), methods=["GET"], response_class=HTMLResponse)


@router.get("/plans/{plan_id}", response_class=HTMLResponse)
def plan_page(req: Request, plan_id: str):
    return render(req, "plan.html", plan_id=plan_id)


@router.get("/passport/{passport_id}", response_class=HTMLResponse)
def passport_page(req: Request, passport_id: str):
    return render(req, "passport.html", passport_id=passport_id)
