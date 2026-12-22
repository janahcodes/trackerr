import { useEffect, useState } from 'react'
import { usePrefsStore, apiFetch } from '../store'
import s from './PreferencesPage.module.css'

const WORK_STYLES=[{value:'deep_focus',label:'Deep Focus',desc:'Long uninterrupted sessions'},{value:'collaborative',label:'Collaborative',desc:'Frequent switching & comms'},{value:'mixed',label:'Mixed',desc:'Balance of both'}]
const WORK_TYPES=[{value:'coding',label:'{ }',desc:'Software development'},{value:'writing',label:'✍',desc:'Writing & content'},{value:'research',label:'🔍',desc:'Research & analysis'},{value:'design',label:'✦',desc:'Design & creative'},{value:'management',label:'⊞',desc:'Meetings & planning'},{value:'knowledge_work',label:'💡',desc:'General knowledge work'}]
const SENSITIVITIES=[{value:'low',label:'Relaxed',desc:'Only alert on clear distractions',color:'#10b981'},{value:'medium',label:'Balanced',desc:'Standard sensitivity',color:'#f59e0b'},{value:'high',label:'Strict',desc:'Alert on any focus drift',color:'#ef4444'}]
const NOTIF_LEVELS=[{value:'all',label:'All'},{value:'important',label:'Important'},{value:'critical',label:'Critical only'},{value:'none',label:'Silent'}]
const HOURS=Array.from({length:24},(_,i)=>({value:i,label:`${String(i).padStart(2,'0')}:00`}))

// Advanced questionnaire — answers feed the LLM via prefs.profileData.
// Each entry: { key, question, options:[...], multi?:bool }
const ADVANCED_QUESTIONS = [
  { group: 'Work Style & Environment', items: [
    { key: 'work_location',       question: 'Where do you usually work?',          options: ['Open office','Private office','Home','Coffee shop','Varies'] },
    { key: 'interruptions_per_hr',question: 'Interruptions per hour',                options: ['0-1','2-3','4-5','6+'] },
    { key: 'noise_cancelling',    question: 'Noise-cancelling headphones?',          options: ['Yes','No','Sometimes'] },
    { key: 'phone_on_desk',       question: 'Phone on desk while working?',          options: ['Always','Sometimes','Never'] },
  ]},
  { group: 'Digital Habits', items: [
    { key: 'tabs_open',     question: 'Tabs typically open?',  options: ['1-5','6-10','11-20','21+'] },
    { key: 'multi_monitor', question: 'Multiple monitors?',     options: ['Yes','No'] },
    { key: 'music_freq',    question: 'Music while working?',   options: ['Always','Sometimes','Never'] },
    { key: 'music_type',    question: 'Music type',             options: ['Classical','Lo-fi','Ambient','Podcasts','None'] },
  ]},
  { group: 'Distraction Triggers (ML Training)', items: [
    { key: 'emotion_triggers', question: 'Emotions that trigger distractions', options: ['Boredom','Anxiety','Overwhelm','Fatigue','All','None'], multi: true },
    { key: 'social_when_stuck',question: 'Check social media when stuck?',     options: ['Always','Sometimes','Never'] },
    { key: 'distract_time',    question: 'Distractions happen more at...',     options: ['Morning','Afternoon','Evening','Late night'] },
    { key: 'biggest_distract', question: 'Biggest distraction',                options: ['Social media','News','Email','Messaging','Video streaming','Gaming','Shopping','Other'] },
  ]},
  { group: 'Break Habits', items: [
    { key: 'break_length',  question: 'Typical break length',     options: ['1-2 min','3-5 min','6-10 min','11-15 min','15+ min'] },
    { key: 'break_activity',question: 'What do you do on breaks?',options: ['Stretch','Walk','Snack','Social media','Chat','Other'], multi: true },
    { key: 'pomodoro',      question: 'Use Pomodoro technique?',  options: ['Yes','No','Want to try'] },
  ]},
  { group: 'ML & Detection Settings', items: [
    { key: 'rate_alerts',     question: 'Help improve ML by rating alerts?', options: ['Yes','No'] },
    { key: 'detection_level', question: 'Distraction detection sensitivity', options: ['Low (50%)','Medium (70%)','High (85%)','Adaptive'] },
    { key: 'use_time_of_day', question: 'Use time of day in predictions?',   options: ['Yes','No'] },
    { key: 'learn_calendar',  question: 'Learn from calendar events?',       options: ['Yes','No'] },
  ]},
  { group: 'Side Panel Customization', items: [
    { key: 'sidepanel_detail', question: 'Detail level in side panel', options: ['Minimal','Standard','Detailed'] },
  ]},
]

function Sec({title,children}){return <div className={s.section}><div className={s.sectionTitle}>{title}</div>{children}</div>}
function Opt({selected,onClick,color,children}){return <div className={`${s.opt} ${selected?s.optSel:''}`} style={selected&&color?{borderColor:color,background:color+'18'}:{}} onClick={onClick}>{children}</div>}

// Apps outside Chrome (seen by the Mac helper). Each person picks their own; nothing is built in.
function AppList({title,hint,listKey,otherKey,tone,placeholder,form,setProfile,seen}){
  const [text,setText]=useState('')
  const list=form.profileData?.[listKey]||[]
  const other=form.profileData?.[otherKey]||[]
  const add=name=>{
    const n=name.trim()
    if(!n||list.some(a=>a.toLowerCase()===n.toLowerCase())) return
    setProfile(listKey,[...list,n])
    setProfile(otherKey,other.filter(a=>a.toLowerCase()!==n.toLowerCase()))
  }
  const offer=seen.filter(a=>![...list,...other].some(x=>x.toLowerCase()===a.toLowerCase()))
  return(
    <Sec title={title}>
      <p className={s.hint}>{hint}</p>
      <div className={s.tagList}>{list.map((app,i)=><span key={app} className={`${s.tag} ${tone}`}>{app}<button onClick={()=>setProfile(listKey,list.filter((_,j)=>j!==i))}>✕</button></span>)}</div>
      <div className={s.tagInput}><input className={s.input} placeholder={placeholder} value={text} onChange={e=>setText(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){add(text);setText('')}}}/><button className={s.addBtn} onClick={()=>{add(text);setText('')}}>+</button></div>
      {offer.length>0&&<p className={s.hint} style={{marginTop:8}}>Apps you used recently: {offer.map(a=><button key={a} className={s.tag} style={{cursor:'pointer',marginRight:6}} onClick={()=>add(a)}>+ {a}</button>)}</p>}
    </Sec>
  )
}

export default function PreferencesPage(){
  const {prefs,fetch,update}=usePrefsStore()
  const [form,setForm]=useState(null)
  const [saving,setSaving]=useState(false)
  const [saved,setSaved]=useState(false)
  const [newA,setNewA]=useState('')
  const [newB,setNewB]=useState('')
  const [advancedOpen,setAdvancedOpen]=useState(false)

  // Custom URL labels
  const [customLabels,setCustomLabels]=useState({})
  const [newLabelUrl,setNewLabelUrl]=useState('')
  const [newLabelName,setNewLabelName]=useState('')

  useEffect(()=>{fetch().then(p=>setForm({...p,profileData:p?.profileData||{}}))},[])
  const [seenApps,setSeenApps]=useState([])
  useEffect(()=>{apiFetch('/events/apps').then(a=>setSeenApps(Array.isArray(a)?a:[])).catch(()=>{})},[])

  // Load saved custom labels on mount
  useEffect(()=>{
    try{
      const saved=JSON.parse(localStorage.getItem('trackerr-custom-labels')||'{}')
      if(saved&&typeof saved==='object'&&!Array.isArray(saved)) setCustomLabels(saved)
    }catch{}
  },[])

  const set=(k,v)=>setForm(f=>({...f,[k]:v}))
  const setProfile=(k,v)=>setForm(f=>({...f,profileData:{...(f.profileData||{}),[k]:v}}))
  const toggleProfileMulti=(k,opt)=>setForm(f=>{
    const cur=Array.isArray(f.profileData?.[k])?f.profileData[k]:[]
    const next=cur.includes(opt)?cur.filter(x=>x!==opt):[...cur,opt]
    return {...f,profileData:{...(f.profileData||{}),[k]:next}}
  })
  const labelRulesText=(form?.profileData?.label_rules||[]).join('\n')

  const addCustomLabel=()=>{
    const url=newLabelUrl.trim(), name=newLabelName.trim()
    if(!url||!name) return
    const next={...customLabels,[url]:name}
    setCustomLabels(next)
    try{localStorage.setItem('trackerr-custom-labels',JSON.stringify(next))}catch{}
    setNewLabelUrl(''); setNewLabelName('')
  }
  const removeCustomLabel=(url)=>{
    const next={...customLabels}; delete next[url]
    setCustomLabels(next)
    try{localStorage.setItem('trackerr-custom-labels',JSON.stringify(next))}catch{}
  }

  const handleSave=async()=>{
    setSaving(true)
    try{
      await update(form)
      // Persist custom labels locally and push to extension background
      try{localStorage.setItem('trackerr-custom-labels',JSON.stringify(customLabels))}catch{}
      window.postMessage({source:'TRACKERR_DASH',type:'SET_CUSTOM_LABELS',payload:{labels:customLabels}},'*')
      setSaved(true); setTimeout(()=>setSaved(false),2000)
    }catch(_){}
    finally{setSaving(false)}
  }

  if(!form) return <div className={s.loading}>Loading...</div>

  return(
    <div className={s.page}>
      <div className={s.header}>
        <div>
          <h1 className={s.title}>Preferences</h1>
          <p className={s.sub}>These settings directly improve how Trackerr predicts your focus state</p>
        </div>
        <button className={`${s.saveBtn} ${saved?s.saved:''}`} onClick={handleSave} disabled={saving}>
          {saved?'✓ Saved':saving?'Saving...':'Save Changes'}
        </button>
      </div>

      <div className={s.grid}>
        <div className={s.col}>
          <Sec title="HOW DO YOU WORK?">
            <div className={s.row3}>
              {WORK_STYLES.map(ws=><Opt key={ws.value} selected={form.workStyle===ws.value} onClick={()=>set('workStyle',ws.value)} color="#6366f1"><span className={s.optLabel}>{ws.label}</span><span className={s.optDesc}>{ws.desc}</span></Opt>)}
            </div>
          </Sec>
          <Sec title="PRIMARY WORK TYPE">
            <div className={s.row3}>
              {WORK_TYPES.map(wt=><Opt key={wt.value} selected={form.primaryWorkType===wt.value} onClick={()=>set('primaryWorkType',wt.value)} color="#8b5cf6"><span className={s.optEmoji}>{wt.label}</span><span className={s.optDesc}>{wt.desc}</span></Opt>)}
            </div>
          </Sec>
          <Sec title="DISTRACTION SENSITIVITY">
            <div className={s.row3}>
              {SENSITIVITIES.map(sv=><Opt key={sv.value} selected={form.distractionSensitivity===sv.value} onClick={()=>set('distractionSensitivity',sv.value)} color={sv.color}><span className={s.optLabel} style={{color:sv.color}}>{sv.label}</span><span className={s.optDesc}>{sv.desc}</span></Opt>)}
            </div>
          </Sec>
          <Sec title="NOTIFICATIONS">
            <div className={s.row4}>
              {NOTIF_LEVELS.map(n=><Opt key={n.value} selected={form.notificationLevel===n.value} onClick={()=>set('notificationLevel',n.value)}><span className={s.optLabel}>{n.label}</span></Opt>)}
            </div>
          </Sec>
        </div>

        <div className={s.col}>
          <Sec title="SESSION TARGETS">
            <div className={s.rangeGroup}>
              <div className={s.rangeItem}>
                <label className={s.rangeLabel}>Focus Session Target</label>
                <div className={s.rangeRow}><input type="range" min={15} max={240} step={5} className={s.range} value={form.focusSessionTargetMinutes} onChange={e=>set('focusSessionTargetMinutes',parseInt(e.target.value))}/><span className={s.rangeVal}>{form.focusSessionTargetMinutes}min</span></div>
              </div>
              <div className={s.rangeItem}>
                <label className={s.rangeLabel}>Break Reminder</label>
                <div className={s.rangeRow}><input type="range" min={10} max={120} step={5} className={s.range} value={form.breakReminderMinutes} onChange={e=>set('breakReminderMinutes',parseInt(e.target.value))}/><span className={s.rangeVal}>Every {form.breakReminderMinutes}min</span></div>
              </div>
            </div>
          </Sec>
          <Sec title="WORK HOURS">
            <div className={s.hoursRow}>
              <div className={s.field}><label className={s.fieldLabel}>START</label><select className={s.select} value={form.workHoursStart} onChange={e=>set('workHoursStart',parseInt(e.target.value))}>{HOURS.map(h=><option key={h.value} value={h.value}>{h.label}</option>)}</select></div>
              <div className={s.hoursDash}>→</div>
              <div className={s.field}><label className={s.fieldLabel}>END</label><select className={s.select} value={form.workHoursEnd} onChange={e=>set('workHoursEnd',parseInt(e.target.value))}>{HOURS.map(h=><option key={h.value} value={h.value}>{h.label}</option>)}</select></div>
            </div>
          </Sec>
          <Sec title="ALWAYS PRODUCTIVE SITES">
            <div className={s.tagList}>{(form.allowedSites||[]).map((site,i)=><span key={i} className={`${s.tag} ${s.tagGreen}`}>{site}<button onClick={()=>set('allowedSites',form.allowedSites.filter((_,j)=>j!==i))}>✕</button></span>)}</div>
            <div className={s.tagInput}><input className={s.input} placeholder="notion.so" value={newA} onChange={e=>setNewA(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&newA.trim()){set('allowedSites',[...(form.allowedSites||[]),newA.trim()]);setNewA('')}}}/><button className={s.addBtn} onClick={()=>{if(newA.trim()){set('allowedSites',[...(form.allowedSites||[]),newA.trim()]);setNewA('')}}}>+</button></div>
          </Sec>
          <Sec title="ALWAYS DISTRACTING SITES">
            <div className={s.tagList}>{(form.blockedSites||[]).map((site,i)=><span key={i} className={`${s.tag} ${s.tagRed}`}>{site}<button onClick={()=>set('blockedSites',form.blockedSites.filter((_,j)=>j!==i))}>✕</button></span>)}</div>
            <div className={s.tagInput}><input className={s.input} placeholder="reddit.com" value={newB} onChange={e=>setNewB(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&newB.trim()){set('blockedSites',[...(form.blockedSites||[]),newB.trim()]);setNewB('')}}}/><button className={s.addBtn} onClick={()=>{if(newB.trim()){set('blockedSites',[...(form.blockedSites||[]),newB.trim()]);setNewB('')}}}>+</button></div>
          </Sec>
          <AppList title="WORK APPS (OUTSIDE CHROME)" hint="When you leave Chrome, time in these apps counts as focus. Use the name shown in your Mac's menu bar." listKey="workApps" otherKey="distractionApps" tone={s.tagGreen} placeholder="Notes" form={form} setProfile={setProfile} seen={seenApps}/>
          <AppList title="DISTRACTING APPS" hint="Time in these apps counts as distraction. Apps on neither list show as unknown." listKey="distractionApps" otherKey="workApps" tone={s.tagRed} placeholder="Messages" form={form} setProfile={setProfile} seen={seenApps}/>
          <Sec title="CUSTOM URL LABELS">
            <p className={s.hint}>Assign a display label to any URL fragment — shown in your live feed and sidepanel instead of the raw URL.</p>
            {Object.keys(customLabels).length>0&&(
              <div className={s.tagList} style={{marginBottom:8,flexDirection:'column',gap:5}}>
                {Object.entries(customLabels).map(([url,name])=>(
                  <span key={url} className={s.tag} style={{background:'#6366f118',borderColor:'#6366f133',display:'flex',alignItems:'center',gap:6,width:'fit-content'}}>
                    <span style={{color:'var(--accent)',fontWeight:600,fontSize:12}}>{url}</span>
                    <span style={{color:'var(--text3)',fontSize:11}}>→</span>
                    <span style={{color:'var(--text2)',fontSize:12}}>{name}</span>
                    <button onClick={()=>removeCustomLabel(url)} style={{marginLeft:4}}>✕</button>
                  </span>
                ))}
              </div>
            )}
            <div className={s.tagInput}>
              <input
                className={s.input}
                placeholder="URL fragment (e.g. github.com)"
                value={newLabelUrl}
                onChange={e=>setNewLabelUrl(e.target.value)}
                onKeyDown={e=>{ if(e.key==='Enter') addCustomLabel() }}
                style={{flex:1}}
              />
              <input
                className={s.input}
                placeholder="Label (e.g. Coding)"
                value={newLabelName}
                onChange={e=>setNewLabelName(e.target.value)}
                onKeyDown={e=>{ if(e.key==='Enter') addCustomLabel() }}
                style={{flex:1}}
              />
              <button className={s.addBtn} onClick={addCustomLabel} title="Add label">+</button>
            </div>
            <p className={s.hint} style={{marginTop:6}}>Labels are saved when you click <strong>Save Changes</strong>.</p>
          </Sec>
          <Sec title="TELL THE MODEL ABOUT YOU">
            <p className={s.hint}>Used in LLM reasoning — describe your work, tools, and exceptions.</p>
            <textarea className={s.textarea} rows={4} placeholder="e.g. I'm a developer. I use GitHub, Notion, Figma. YouTube is sometimes research but usually a distraction." value={form.customContext||''} onChange={e=>set('customContext',e.target.value)}/>
          </Sec>
        </div>
      </div>

      {/* ── Advanced profile questionnaire — feeds the LLM ───────────────── */}
      <div className={s.section} style={{marginTop:24}}>
        <button
          onClick={()=>setAdvancedOpen(o=>!o)}
          style={{width:'100%',padding:'14px 18px',display:'flex',alignItems:'center',justifyContent:'space-between',background:'#161624',border:'1px solid #252538',borderRadius:10,color:'#f1f1f8',fontSize:13,fontWeight:600,cursor:'pointer',textAlign:'left'}}
        >
          <span>{advancedOpen ? '▾' : '▸'} Help us classify better — answer more questions about your habits</span>
          <span style={{fontSize:11,color:'#8b8b9c',fontWeight:500}}>{advancedOpen ? 'hide' : 'show'}</span>
        </button>

        {advancedOpen && (
          <div style={{marginTop:16,display:'grid',gap:24}}>
            <p className={s.hint}>These answers personalise the LLM's distraction classifier just for you. Skip anything you don't want to share — only filled fields are sent to the model.</p>
            {ADVANCED_QUESTIONS.map(group => (
              <div key={group.group}>
                <div className={s.sectionTitle} style={{marginBottom:10}}>{group.group.toUpperCase()}</div>
                <div style={{display:'grid',gap:14}}>
                  {group.items.map(q => (
                    <div key={q.key}>
                      <label className={s.fieldLabel} style={{display:'block',marginBottom:6}}>{q.question}</label>
                      <div style={{display:'flex',flexWrap:'wrap',gap:6}}>
                        {q.options.map(opt => {
                          const cur = form.profileData?.[q.key]
                          const selected = q.multi ? Array.isArray(cur) && cur.includes(opt) : cur === opt
                          return (
                            <button
                              key={opt}
                              type="button"
                              onClick={()=> q.multi ? toggleProfileMulti(q.key,opt) : setProfile(q.key, selected ? null : opt)}
                              style={{
                                padding:'7px 12px',borderRadius:8,fontSize:12,fontWeight:500,cursor:'pointer',
                                border: selected ? '1px solid #6366f1' : '1px solid #252538',
                                background: selected ? '#6366f118' : '#0f0f17',
                                color: selected ? '#a5b4fc' : '#c7c7d3',
                              }}
                            >{opt}</button>
                          )
                        })}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}

            <div>
              <div className={s.sectionTitle} style={{marginBottom:10}}>CUSTOM LABEL RULES</div>
              <p className={s.hint}>One per line — format <code>domain → Label</code>. Example: <code>github.com → Coding</code></p>
              <textarea
                className={s.textarea}
                rows={5}
                placeholder={'github.com → Coding\nyoutube.com/watch* → Video'}
                value={labelRulesText}
                onChange={e=>setProfile('label_rules', e.target.value.split('\n').map(l=>l.trim()).filter(Boolean))}
              />
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
