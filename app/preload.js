// 화면(renderer)에 넘기는 기능 — 이것 말고는 화면이 PC에 닿지 못한다.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('api', {
  state: () => ipcRenderer.invoke('state'),
  scan: () => ipcRenderer.invoke('scan'),
  cancel: () => ipcRenderer.invoke('cancel'),
  ignore: (id, item, add) => ipcRenderer.invoke('ignore', { id, item, add }),
  config: (cfg) => ipcRenderer.invoke('config', cfg),
  pickFolder: (title) => ipcRenderer.invoke('pick-folder', title),
  copy: (text) => ipcRenderer.invoke('copy', text),
  openPath: (p) => ipcRenderer.invoke('open-path', p),
  openReport: (dir, page) => ipcRenderer.invoke('open-report', { dir, page }),
  showInFolder: (p) => ipcRenderer.invoke('show-in-folder', p),
  aiReport: (dir, filter) => ipcRenderer.invoke('ai-report', { dir, filter }),
  reportProblem: (kind, item) => ipcRenderer.invoke('report-problem', { kind, item }),
  checkUpdate: () => ipcRenderer.invoke('check-update'),
  doUpdate: () => ipcRenderer.invoke('do-update'),
  onUpdateProgress: (fn) => ipcRenderer.on('update-progress', (_e, m) => fn(m)),
  openRelease: (page) => ipcRenderer.invoke('open-release', page),
  onProgress: (fn) => ipcRenderer.on('progress', (_e, p) => fn(p)),
  diagPlan: (kind) => ipcRenderer.invoke('diag-plan', kind),
  diagRun: (kind) => ipcRenderer.invoke('diag-run', kind),
  diagCancel: () => ipcRenderer.invoke('diag-cancel'),
  diagOpen: () => ipcRenderer.invoke('diag-open'),
  diagPlanClear: () => ipcRenderer.invoke('diag-plan-clear'),
});
