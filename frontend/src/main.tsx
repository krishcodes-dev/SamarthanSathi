import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
// Manrope, self-hosted: the CSP allows fonts only from the site itself.
import '@fontsource-variable/manrope';
import './index.css';
import App from './App';

createRoot(document.getElementById('root')!).render(
    <StrictMode>
        <App />
    </StrictMode>,
);
