import test from 'node:test';
import assert from 'node:assert/strict';
import { libsView } from '../static/js/libs.js';

test('each state has its text and button', () => {
  assert.equal(libsView('none'), null);
  assert.equal(libsView('needed').button, 'Instalar bibliotecas');
  assert.match(libsView('needed').text, /requirements\.txt/);
  assert.match(libsView('needed').text, /internet/);
  assert.equal(libsView('rebuild').confirm, true);
  assert.equal(libsView('needed').confirm, undefined);
  assert.equal(libsView('blocked').button, null);
  assert.equal(libsView('running').button, null);
  assert.equal(libsView('error').button, 'Tentar de novo');
});
