# Frontend

这里是 React + Vite 工单前端。开发服务器会把 API 请求代理到 FastAPI；生产构建产物会写入 `backend/app/static`，由 FastAPI 统一托管。

```powershell
npm install
npm run dev
npm run build
```
