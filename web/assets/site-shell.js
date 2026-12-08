// 共用栏目状态；静态导航在禁用脚本时仍可使用。
for(const a of document.querySelectorAll('.product-header nav a'))if((new URL(a.href).pathname===location.pathname||(new URL(a.href).pathname==='/parks'&&location.pathname.startsWith('/parks/')))||(location.pathname==='/'&&new URL(a.href).pathname==='/about'))a.setAttribute('aria-current','page');
