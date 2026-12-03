const jsdom = require('jsdom');
const { JSDOM } = jsdom;
const fs = require('fs');
const dom = new JSDOM(`<!DOCTYPE html><html><body><div id="root"></div></body></html>`, { runScripts: 'dangerously' });
global.window = dom.window;
global.document = dom.window.document;
global.navigator = dom.window.navigator;
const scriptContent = fs.readFileSync('dist/assets/index-vlyMtCVT.js', 'utf-8');
try {
  dom.window.eval(scriptContent);
  console.log('Script loaded successfully');
} catch (e) {
  console.error('Error loading script:', e);
}
