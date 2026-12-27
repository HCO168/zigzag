'use strict';
const main=document.querySelector('main');
async function refresh(open){
  main.textContent='Loading…';
  try{
    const {list}=await chrome.runtime.sendMessage({open});
    if(!list)throw Error();
    main.textContent=list.length?'':'No closed groups';
    for(const group of list){
      const button=document.createElement('button');
      button.textContent=group.name+' ('+group.count+')';
      button.onclick=()=>refresh(group.name);
      main.append(button,document.createElement('br'));
    }
  }catch{main.textContent='Sync unavailable. Reopen to retry.'}
}
refresh();
