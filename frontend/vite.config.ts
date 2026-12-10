import { defineConfig } from 'vite';
export default defineConfig({server:{host:'127.0.0.1',proxy:{'/api':{target:'http://127.0.0.1:'+(process.env.CODEATLAS_PORT || '8000'),ws:true,rewrite:p=>p.replace(/^\/api/,'')}}}});
