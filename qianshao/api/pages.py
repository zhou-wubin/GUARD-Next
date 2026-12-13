"""Public pages share a single server-rendered header and footer."""
from fastapi.responses import HTMLResponse
from ..config import get_settings


def page(name,headers=None):
    root=get_settings().web_dir
    html=(root/name).read_text(encoding='utf-8')
    for slot in ['header','footer']:
        html=html.replace('<!--GUARD_'+slot.upper()+'-->',(root/'partials'/('site-'+slot+'.html')).read_text(encoding='utf-8'))
    html=html.replace('</head>','<link rel="stylesheet" href="/assets/v33.css"><link rel="stylesheet" href="/assets/workbench.css"></head>')
    html=html.replace('</body>','<script type="module" src="/assets/v33-theme.js"></script></body>')
    return HTMLResponse(html,headers=headers)
