import React from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource-variable/archivo/standard.css';
import '@fontsource-variable/martian-mono';
import './theme.css';
import App from './App.jsx';

createRoot(document.getElementById('root')).render(<App />);
