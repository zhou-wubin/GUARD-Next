const storageKey='guard-next-theme';
let theme;
try{theme=localStorage.getItem(storageKey);}catch{}
if(theme==='light'||theme==='dark')document.documentElement.dataset.theme=theme;
const button=document.createElement('button');
button.type='button';button.className='guard-theme-toggle';
function sync(){const light=document.documentElement.dataset.theme==='light';button.textContent=light?'深色外观':'浅色外观';button.setAttribute('aria-label','切换为'+(light?'深色':'浅色')+'外观');}
button.addEventListener('click',()=>{const next=document.documentElement.dataset.theme==='light'?'dark':'light';document.documentElement.dataset.theme=next;try{localStorage.setItem(storageKey,next);}catch{}sync();});
sync();document.body.append(button);
