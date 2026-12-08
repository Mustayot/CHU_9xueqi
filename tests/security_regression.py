"""Offline Chromium regression tests. Run: python tests/security_regression.py."""
import os
import json
from pathlib import Path
import unittest
from playwright.sync_api import sync_playwright

HTML = Path(os.environ.get('CHU_TEST_HTML', Path(__file__).resolve().parents[1] / 'main.html')).resolve()
MOCK = r'''(() => {
  window.mock = { calls: [], pending: [], hold: [], expired: false, badIdentity: false, rejectLogin: false, expireNewToken: false };
  window.fetch = async (url, options = {}) => {
    const path = new URL(url).pathname.split('/v1/')[1];
    const token = options.headers?.Authorization || '';
    const params = JSON.parse(new URL(url).searchParams.get('params') || '{}');
    mock.calls.push({path, token});
    const account = token === 'token-A' ? 'A' : 'B';
    const response = (data, code = 0) => ({status: 200, text: async () => JSON.stringify({code, data})});
    if (path === 'token') {
      const input = JSON.parse(new URLSearchParams(options.body).get('params'));
      if (mock.hold.includes(path)) await new Promise(resolve => mock.pending.push({path, resolve, signal: options.signal}));
      if (mock.rejectLogin) return response(null, 10002);
      mock.expired = mock.expireNewToken;
      return response({access_token: 'token-' + input.code});
    }
    if (!['token-A', 'token-B'].includes(token) || mock.expired) return response(null, 10001);
    if (mock.hold.includes(path)) {
      await new Promise(resolve => mock.pending.push({path, resolve, signal: options.signal}));
    }
    if (path === 'student/user/my-info') return response(mock.badIdentity ? {} : {id: account, code: account, name: 'Student ' + account});
    const row = {id: 'shared', name: 'Activity ' + account, startTime: '2099-01-01', endTime: '2099-01-02', status: 4};
    if (path === 'page/activity/list') return response({list: params.pageNum === 1 ? [row] : [], lastPage: true});
    if (path === 'activity/my-list') return response({list: account === 'A' && params.pageNum === 1 ? [row] : [], lastPage: true});
    if (path === 'activity/detail/participant') return response({...row, introduce:'Detail ' + account});
    if (path === 'activity/noticeList') return response({list: [{id: account, title: 'Notice ' + account, content: 'Notice ' + account}]});
    if (path === 'organization/department') return response([{id: account, name: 'Department ' + account}]);
    throw Error('Unexpected API route ' + path);
  };
})();'''

class SecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=os.environ.get('CHROMIUM', '/usr/bin/chromium'), args=['--no-sandbox'])
    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls.pw.stop()
    def setUp(self):
        self.context = self.browser.new_context()
        self.context.route('**/*', lambda r: r.abort())
        self.errors = []
        self.page = None
        self.reload_document()
    def reload_document(self, initial_mock=""):
        storage = self.js('''() => [localStorage.dump(), sessionStorage.dump()]''') if self.page else [{}, {}]
        if self.page: self.page.close()
        self.page = self.context.new_page()
        self.page.on('pageerror', lambda e: self.errors.append(str(e)))
        self.page.on('dialog', lambda d: d.accept())
        storage_mock = '''const makeStorage = initial => {
          const values = new Map(Object.entries(initial));
          return {get length(){return values.size}, key(i){return [...values.keys()][i] ?? null},
            getItem(k){return values.get(String(k)) ?? null}, setItem(k,v){values.set(String(k),String(v))},
            removeItem(k){values.delete(String(k))}, clear(){values.clear()}, dump(){return Object.fromEntries(values)}};
        };'''
        self.page.evaluate(storage_mock + '\nObject.defineProperty(window, "localStorage", {value:makeStorage(' + json.dumps(storage[0]) + ')});' +
            'Object.defineProperty(window, "sessionStorage", {value:makeStorage(' + json.dumps(storage[1]) + ')});' + MOCK + '\n' + initial_mock)
        self.page.set_content(HTML.read_text(encoding='utf-8'))
    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [])
    def js(self, script): return self.page.evaluate(script)
    def wait(self, script): self.page.wait_for_function(script, timeout=5000)
    def login(self, account, remember=True):
        self.page.locator('#accountInput').fill(account)
        self.page.locator('#passwordInput').fill('synthetic-secret-' + account)
        self.page.locator('#rememberLogin').set_checked(remember)
        self.page.locator('#loginButton').click()
        self.wait(f'state.isLogin && state.user?.id === "{account}" && !state.loading')
    def logout(self):
        self.page.locator('#accountButton').click()
        self.wait('!state.isLogin && !state.token')
    def test_legacy_cleanup_and_reload(self):
        self.js('''() => {
          localStorage.setItem(LOGIN_CREDENTIALS_KEY, JSON.stringify({enabled:true,account:'A',password:'legacy-secret'}));
          localStorage.setItem(TOKEN_KEY,'token-A');
          localStorage.setItem(FAVORITES_KEY,'["legacy"]');
          localStorage.setItem(ICS_CACHE_KEY,'{"events":[]}');
          localStorage.setItem(ACTIVITY_STORE_KEY+':A','{"activities":[{"id":"legacy"}],"details":[],"user":{"name":"Legacy private"}}');
          sessionStorage.setItem(CACHE_KEY,'{"activities":[{"id":"legacy"}],"details":[]}');
          localStorage.setItem('unrelated','preserved');
        }''')
        self.reload_document(); self.wait('state.isLogin && state.user?.id === "A" && !state.loading')
        self.assertTrue(self.js('!localStorage.getItem(TOKEN_KEY) && !localStorage.getItem(FAVORITES_KEY) && !localStorage.getItem(ICS_CACHE_KEY) && !localStorage.getItem(ACTIVITY_STORE_KEY+":A") && !sessionStorage.getItem(CACHE_KEY)'))
        self.assertTrue(self.js('rememberedCredentials().password === "legacy-secret" && rememberedCredentials().owner === accountScope'))
        self.assertEqual(self.js('mock.calls.filter(x=>x.path==="token").length'), 1)
        self.assertEqual(self.js('elements.passwordInput.value'), '')
        self.assertEqual(self.js('localStorage.getItem("unrelated")'), 'preserved')
        self.reload_document(); self.wait('state.isLogin && state.user?.id === "A" && !state.loading')
        self.assertEqual(self.js('mock.calls.filter(x=>x.path==="token").length'), 0)
        self.logout(); self.reload_document(); self.wait('!state.isLogin')
        self.assertEqual(self.js('mock.calls.length'), 0)
        self.assertTrue(self.js('!state.user && !state.activities.length && !sessionStorage.getItem(TOKEN_KEY) && !rememberedCredentials()'))
    def test_remembered_password_and_fresh_tab_login(self):
        self.login('A')
        self.assertEqual(self.js('rememberedCredentials().password'), 'synthetic-secret-A')
        self.js('sessionStorage.clear()')
        self.reload_document(); self.wait('state.isLogin && state.user?.id === "A" && !state.loading')
        self.assertEqual(self.js('mock.calls.filter(x=>x.path==="token").length'), 1)
    def test_expired_token_on_reload_recovers_same_account(self):
        self.login('A')
        self.reload_document('mock.expired = true;')
        self.wait('state.isLogin && state.user?.id === "A" && !state.loading')
        self.assertEqual(self.js('mock.calls.filter(x=>x.path==="token").length'), 1)
    def test_expired_token_on_reload_rejects_foreign_credentials(self):
        self.login('A')
        self.js('''() => localStorage.setItem(LOGIN_CREDENTIALS_KEY, JSON.stringify({enabled:true,account:'B',password:'synthetic-secret-B',owner:identityScope({id:'B'})}))''')
        self.reload_document('mock.expired = true;')
        self.wait('!state.isLogin && !elements.loginButton.disabled')
        self.assertEqual(self.js('mock.calls.filter(x=>x.path==="token").length'), 0)
        self.assertTrue(self.js('!state.user && !state.activities.length'))
    def test_opt_out_does_not_store_password(self):
        self.login('A', remember=False)
        self.assertFalse(self.js('JSON.stringify(localStorage.dump()).includes("synthetic-secret") || JSON.stringify(sessionStorage.dump()).includes("synthetic-secret")'))
        self.js('sessionStorage.clear()')
        self.reload_document(); self.assertFalse(self.js('elements.loginView.hidden'))
        self.assertEqual(self.js('mock.calls.length'), 0)
    def test_account_switch_and_restore(self):
        self.login('A')
        self.js('''() => { toggleFavorite('shared'); state.scheduleEvents=[{uid:'a',summary:'Private A',start:1,end:2}]; state.scheduleFileName='A.ics'; saveIcsCache(); }''')
        self.assertTrue(self.js('state.activities[0].registered'))
        self.logout()
        self.assertTrue(self.js('!state.user && !state.favoriteIds.size && !state.scheduleEvents.length && !state.activities.length && !state.detailMap.size && !state.departmentMap.size && !elements.welcomeLine.textContent'))
        self.login('B')
        self.assertTrue(self.js('!state.favoriteIds.size && !state.scheduleEvents.length && !state.activities[0].registered && state.activities[0].name === "Activity B"'))
        self.assertFalse(self.js('elements.activityList.textContent.includes("Activity A")'))
        self.logout(); self.login('A')
        self.assertTrue(self.js('state.favoriteIds.has("shared") && state.scheduleEvents[0].summary === "Private A" && state.activities[0].registered'))
    def test_expiration_requires_manual_login_without_credentials(self):
        self.login('A', remember=False)
        self.js('mock.expired = true')
        self.js('loadActivities(true)')
        self.wait('!state.isLogin')
        self.assertIn('失效', self.js('elements.loginMessage.textContent'))
        self.assertEqual(self.js('mock.calls.filter(x=>x.path==="token").length'), 1)
        self.reload_document(); self.wait('!state.isLogin')
        self.assertEqual(self.js('mock.calls.length'), 0)
    def test_expiration_automatically_recovers_same_account(self):
        self.login('A')
        self.js('mock.expired = true')
        self.js('loadActivities(true)')
        self.wait('state.isLogin && state.user?.id === "A" && !state.loading && mock.calls.filter(x=>x.path==="token").length === 2')
        self.assertTrue(self.js('rememberedCredentials().owner === accountScope'))
    def test_expiry_does_not_recover_another_account(self):
        self.login('A')
        self.js('''() => {localStorage.setItem(LOGIN_CREDENTIALS_KEY, JSON.stringify({enabled:true,account:'B',password:'synthetic-secret-B',owner:identityScope({id:'B'})})); mock.expired=true;}''')
        self.js('loadActivities(true)'); self.wait('!state.isLogin')
        self.assertEqual(self.js('mock.calls.filter(x=>x.path==="token").length'), 1)
        self.assertTrue(self.js('!state.user && !state.activities.length'))
    def test_logout_invalidates_pending_reauthentication(self):
        self.login('A')
        self.js('''() => { mock.expired=true; mock.hold=['token']; void loadActivities(true); }''')
        self.wait('mock.pending.some(x=>x.path==="token")')
        self.js('logout()')
        self.assertTrue(self.js('mock.pending[0].signal.aborted'))
        self.js('mock.pending[0].resolve()'); self.page.wait_for_timeout(100)
        self.assertTrue(self.js('!state.isLogin && !state.token && !rememberedCredentials()'))
        self.reload_document(); self.assertEqual(self.js('mock.calls.length'), 0)
    def test_failed_recovery_is_bounded(self):
        self.login('A')
        self.js('mock.expired=true; mock.expireNewToken=true; void loadActivities(true)')
        self.wait('!state.isLogin && !elements.loginButton.disabled && mock.calls.filter(x=>x.path==="token").length === 2')
        self.page.wait_for_timeout(100)
        self.assertEqual(self.js('mock.calls.filter(x=>x.path==="token").length'), 2)
        self.assertTrue(self.js('!state.token && !state.user'))
    def test_stale_detail_and_announcement_responses(self):
        self.login('A')
        self.js('''() => { mock.hold=['activity/detail/participant','activity/noticeList']; void loadActivities(true); void loadAnnouncementsLazy('shared'); }''')
        self.wait('mock.pending.some(x=>x.path==="activity/detail/participant") && mock.pending.some(x=>x.path==="activity/noticeList")')
        self.logout(); self.assertTrue(self.js('mock.pending.every(x=>x.signal.aborted)')); self.js('mock.hold=[]'); self.login('B')
        self.js('mock.pending.splice(0).forEach(x=>x.resolve())')
        self.page.wait_for_timeout(100)
        self.assertTrue(self.js('state.user.id === "B" && state.detailMap.get("shared").name === "Activity B" && !state.activities[0].registered && !state.announcementErrors.size && !state.announcementPromises.size'))
        self.assertFalse(self.js('JSON.stringify(readCache()).includes("Detail A") || JSON.stringify(readCache()).includes("Notice A")'))
    def test_identity_failure_does_not_restore_cache(self):
        self.login('A'); self.logout(); self.js('mock.badIdentity=true')
        self.js('authenticate(()=>"token-A")')
        self.assertTrue(self.js('!state.isLogin && !state.user && !state.activities.length && !sessionStorage.getItem(TOKEN_KEY)'))
    def test_delayed_file_import_and_unbound_registration(self):
        self.login('A')
        self.js('''() => { window.pendingFile = null; window.pendingImport = importActivitiesFile({size: 1,text:()=>new Promise(r=>pendingFile=r)}).catch(e=>e.name); }''')
        self.logout(); self.login('B')
        self.assertEqual(self.js('''async () => { pendingFile(JSON.stringify([{id:'foreign',name:'Foreign',registered:true,isFavorite:true}])); return pendingImport; }'''), 'AbortError')
        self.assertFalse(self.js('state.activities.some(x=>x.id==="foreign")'))
        self.js('''importActivitiesFile({size:1,text:async()=>JSON.stringify([{id:'foreign',name:'Foreign',registered:true,isFavorite:true}])})''')
        self.assertTrue(self.js('!state.activities.find(x=>x.id==="foreign").registered && !state.favoriteIds.has("foreign")'))

    def test_explicit_logout_blocks_reauthentication_paths(self):
        self.login('A')
        self.logout()
        calls = self.js('mock.calls.length')
        self.js('''async () => { await runAutoUpdate(); await loadAnnouncementsLazy('shared'); await updateActivitiesFromUser(); }''')
        self.assertEqual(self.js('mock.calls.length'), calls)
        self.reload_document()
        self.assertFalse(self.js('elements.loginView.hidden'))
        self.assertTrue(self.js('!state.isLogin && !state.token && !state.user && !state.activities.length'))
        self.assertEqual(self.js('mock.calls.length'), 0)

    def test_token_login_and_mismatched_cache_owner(self):
        self.login('A')
        self.js('''() => { const snapshot=readCache(); localStorage.setItem(accountKey('activities'), JSON.stringify({...snapshot,owner:'foreign'})); }''')
        self.assertIsNone(self.js('readCache()'))
        self.logout()
        self.page.locator('#tokenBox summary').click()
        self.page.locator('#tokenInput').fill('Bearer token-B')
        self.page.locator('#tokenLoginButton').click()
        self.wait('state.isLogin && state.user?.id === "B" && !state.loading')
        self.assertEqual(self.js('elements.tokenInput.value'), '')
        self.assertFalse(self.js('state.activities[0].registered'))
    def test_stale_identity_response(self):
        self.js('''() => { mock.hold=['student/user/my-info']; window.oldAuth=authenticate(()=> 'token-A'); }''')
        self.wait('mock.pending.length === 1')
        self.js('logout()')
        self.assertTrue(self.js('mock.pending[0].signal.aborted'))
        self.js('mock.hold=[]')
        self.login('B')
        self.assertFalse(self.js('''async () => { mock.pending[0].resolve(); return oldAuth; }'''))
        self.assertTrue(self.js('state.user.id === "B" && sessionStorage.getItem(TOKEN_KEY) === "token-B"'))
    def test_delayed_calendar_import(self):
        self.login('A')
        self.js('''() => { window.pendingCalendar = null; window.calendarResult = importIcsFile({size:1,name:'A.ics',text:()=>new Promise(r=>pendingCalendar=r)}).catch(e=>e.name); }''')
        self.logout(); self.login('B')
        self.assertEqual(self.js('''async () => { pendingCalendar('BEGIN:VCALENDAR'); return calendarResult; }'''), 'AbortError')
        self.assertTrue(self.js('!state.scheduleEvents.length && !localStorage.getItem(accountKey("ics"))'))

if __name__ == '__main__': unittest.main(verbosity=2)
