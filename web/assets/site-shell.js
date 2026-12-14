// 共用栏目状态；静态导航在禁用脚本时仍可使用。
for(const a of document.querySelectorAll('.product-header nav a'))if((new URL(a.href).pathname===location.pathname||(new URL(a.href).pathname==='/parks'&&location.pathname.startsWith('/parks/')))||(location.pathname==='/'&&new URL(a.href).pathname==='/about'))a.setAttribute('aria-current','page');

// Public pages stay cacheable. Resolve the current account only in the browser.
async function connectAccount() {
  const header=document.querySelector('.product-header > a[href="/member"]');
  if (!header) return;
  const footer=document.querySelector('.footer-links a[href^="/login"]');
  const response=await fetch('/api/auth/me',{cache:'no-store'});
  if (!response.ok) {
    if(response.status===401){
      const next=location.pathname==='/member'?location.pathname+location.search+location.hash:'/member';
      header.href='/login?next='+encodeURIComponent(next);
      header.textContent='登录工作台';
      if(footer)footer.href=header.href;
    }
    return;
  }
  const {role}=await response.json();
  const staff=role!=='client';
  header.href=staff?'/#/workspace':'/member#overview';
  header.textContent=staff?'团队工作台 ↗':'我的工作台 ↗';
  if(footer){
    footer.textContent=staff?'个人工作台':'账号与权益';
    footer.href=staff?'/member':'/member#account';
  }
}
connectAccount().catch(()=>{}); // Keep the original navigation when offline.
