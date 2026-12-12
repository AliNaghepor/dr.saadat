const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('clinicWindow', {
  minimize: () => ipcRenderer.send('clinic-window:minimize'),
  toggleMaximize: () => ipcRenderer.send('clinic-window:toggle-maximize'),
  close: () => ipcRenderer.send('clinic-window:close'),
});
