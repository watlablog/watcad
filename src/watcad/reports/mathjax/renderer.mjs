// WATCAD's offline TeX to static SVG entry point. No DOM, URL loader or external extensions.
import {mathjax} from '@mathjax/src/mjs/mathjax.js';
import {TeX} from '@mathjax/src/mjs/input/tex.js';
import {SVG} from '@mathjax/src/mjs/output/svg.js';
import {liteAdaptor} from '@mathjax/src/mjs/adaptors/liteAdaptor.js';
import {RegisterHTMLHandler} from '@mathjax/src/mjs/handlers/html.js';
import '@mathjax/src/mjs/input/tex/ams/AmsConfiguration.js';

const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);
globalThis.watcadMath = function (source, display) {
    // Construct per expression so that a label or a macro cannot enter another document.
    const tex = new TeX({
        packages: ["base", "ams"],
        maxBuffer: 8 * 1024,
        maxMacros: 256,
        formatError: (jax, error) => {throw new Error(error.message)},
    });
    const document = mathjax.document('', {
        InputJax: tex,
        OutputJax: new SVG({fontCache: 'none'}),
        compileError: (doc, math, error) => {throw error},
        typesetError: (doc, math, error) => {throw error},
    });
    const box = document.convert(source, {display});
    const xml = adaptor.serializeXML(adaptor.firstChild(box));
    if (xml.length > 1024 * 1024) throw new Error('Equation is too large.');
    return xml;
};
