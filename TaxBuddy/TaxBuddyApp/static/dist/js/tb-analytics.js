/* TaxBuddy Umair — privacy-safe GA4 events.
 *
 * Sends ONLY: calculator name, tax year (YYYY-YYYY), page type, link type and
 * public article/calculator paths. Never sends amounts, income bands, CNIC/NTN,
 * names, AI questions, uploaded files, chat text or share-link tokens.
 *
 * Events: calculator_submit, calculation_success, ai_question_sent,
 *         ai_link_click, related_article_click, contact_click, services_click
 */
(function () {
  'use strict';
  if (typeof window.gtag !== 'function') return;

  var CALCULATORS = {
    '/SalaryCalculator/': 'salary', '/BusinessCalculator/': 'business', '/AOPCalculator/': 'aop',
    '/PropertyCalculator/': 'property_rent', '/capital-gains-tax-calculator/': 'capital_gains',
    '/TaxCalculator4C/': 'super_tax_4c', '/freelancer-tax-calculator/': 'freelancer',
    '/advance-tax-calculator/': 'advance_tax', '/late-filing-penalty-calculator/': 'late_filing_penalty',
    '/Withholding-Tax-Card/': 'wht', '/karachi-fmv-calculator/': 'karachi_fmv',
    '/pta-mobile-tax-calculator/': 'pta_mobile', '/zakat-calculator/': 'zakat'
  };
  var ALLOWED = ['calculator_name', 'tax_year', 'page_type', 'link_type', 'method', 'target'];
  var YEAR = /^\d{4}-\d{2,4}$/;

  function pageType(path) {
    path = path || location.pathname;
    if (CALCULATORS[path]) return 'calculator';
    if (path.indexOf('/ai-chat/s/') === 0) return 'shared_chat';
    if (path.indexOf('/ai-chat/') === 0) return 'ai_assistant';
    if (path.indexOf('/articles/') === 0) return 'article';
    if (path === '/') return 'home';
    if (/rates|guides|glossary|sros/.test(path)) return 'reference';
    return 'other';
  }

  // Strip anything that could carry an amount, an ID number or an e-mail.
  function clean(params) {
    var out = {};
    ALLOWED.forEach(function (k) {
      var v = params[k];
      if (v === undefined || v === null || v === '') return;
      v = String(v).slice(0, 80);
      if (k === 'tax_year') { if (YEAR.test(v)) out[k] = v; return; }
      if (/\d{5,}|@/.test(v)) return;                 // amounts, CNIC/NTN, e-mails
      out[k] = v;
    });
    out.page_type = out.page_type || pageType();
    return out;
  }

  function track(name, params) {
    try { window.gtag('event', name, clean(params || {})); } catch (e) {}
  }
  window.tbTrack = track;

  var calcName = CALCULATORS[location.pathname];

  function selectedYear() {
    var el = document.querySelector('.wht-year-btn.active[data-year]');
    if (el) return el.getAttribute('data-year');
    el = document.querySelector('select[name="tax_year_1"], select[name="tax_year"], select[name^="tax_year"]');
    return el ? el.value : '';
  }

  /* ── calculators ───────────────────────────────────────────── */
  if (calcName) {
    document.addEventListener('submit', function (e) {
      if (e.target && e.target.method && e.target.method.toLowerCase() === 'post') {
        track('calculator_submit', { calculator_name: calcName, tax_year: selectedYear() });
      }
    }, true);
    document.addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('.wht-calc-btn, [data-tb-calc]');
      if (b) track('calculator_submit', { calculator_name: calcName, tax_year: selectedYear() });
    }, true);

    // A result block that is on the page (server result) or appears (JS result) = success, once.
    var RESULT = '#calc-results, #calc-result, .calc-result, #whtResult.show, #cv2-live:not([hidden])';
    var sent = false;
    function checkResult() {
      if (sent) return;
      var r = document.querySelector(RESULT);
      if (r && r.offsetParent !== null) {
        sent = true;
        track('calculation_success', { calculator_name: calcName, tax_year: selectedYear() });
      }
    }
    document.addEventListener('DOMContentLoaded', checkResult);
    if (window.MutationObserver) {
      new MutationObserver(checkResult).observe(document.documentElement,
        { subtree: true, attributes: true, attributeFilter: ['class', 'hidden', 'style'] });
    }
  }

  /* ── AI assistant: count questions, never their text ───────── */
  if (pageType() === 'ai_assistant') {
    document.addEventListener('submit', function (e) {
      if (e.target && e.target.id === 'taForm') track('ai_question_sent', { link_type: 'typed' });
    }, true);
    document.addEventListener('click', function (e) {
      if (e.target.closest && e.target.closest('.ta-sug')) track('ai_question_sent', { link_type: 'example' });
    }, true);
  }

  /* ── contact form (conversion) — no field values are read ─── */
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (f && f.getAttribute && /\/contact\/?$/.test(f.getAttribute('action') || '')) {
      track('contact_click', { method: 'contact_form' });
    }
  }, true);

  /* ── links: articles, AI, contact, services ────────────────── */
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href]');
    if (!a) return;
    var href = a.getAttribute('href') || '';
    var url;
    try { url = new URL(href, location.href); } catch (err) { return; }
    if (href.indexOf('tel:') === 0) return track('contact_click', { method: 'phone' });
    if (href.indexOf('mailto:') === 0) return track('contact_click', { method: 'email' });
    if (/wa\.me|whatsapp/.test(url.hostname)) return;          // already sent as whatsapp_click by main.js
    if (url.origin !== location.origin) return;
    var p = url.pathname;
    if (p.indexOf('/ai-chat/') === 0 && p.indexOf('/ai-chat/s/') !== 0 && pageType() !== 'ai_assistant') {
      return track('ai_link_click', { link_type: calcName ? 'calculator_to_ai' : 'page_to_ai', calculator_name: calcName });
    }
    if (p.indexOf('/articles/') === 0) return track('related_article_click', { target: p, calculator_name: calcName });
    if (p.indexOf('/online-services/') === 0) return track('services_click', {});
    if (url.hash === '#contact') return track('contact_click', { method: 'contact_section' });
  }, true);
})();
