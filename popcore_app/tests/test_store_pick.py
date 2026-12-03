"""在这家店: one pick per store on 员工 (owner, 2026-12-02, popcore-work#212). 排班 at a store includes 门店操作 there:
an admin's save of someone's 排班 stores also gives the 门店操作权限 grant, and the grant of someone on a store's
schedule cannot be taken away until the schedule is. Everything is additive: no save removes a grant, a 库存查看
tick or a shift on its own, and a manager's save stays schedule only."""
import json
from contextlib import closing

from support import IsolatedApiCase

from blueprints import users

PAT = 'auth0|pat'
TABLES = ('employee_stores', 'inventory_access', 'inventory_viewers', 'shifts')


class StorePickTests(IsolatedApiCase):
    def setUp(self):
        super().setUp()
        self.app.register_blueprint(users.bp)
        with closing(self.connect()) as con:
            self.mk = con.execute("SELECT id FROM stores WHERE code='MK'").fetchone()[0]
            self.pat = con.execute("INSERT INTO employees(auth0_id, name) VALUES (?, 'Pat')", (PAT,)).lastrowid
            con.commit()

    def rows(self, table, subject=PAT):
        column = 'employee_id' if table in ('employee_stores', 'shifts') else 'auth0_sub'
        value = self.pat if column == 'employee_id' else subject
        with closing(self.connect()) as con:
            return sorted(row[0] for row in con.execute(f'SELECT store_id FROM {table} WHERE {column}=?', (value,)))

    def put(self, codes, role='admin', employee=None):
        return self.client.put(f'/api/employees/{employee or self.pat}/stores', headers=self.headers(role),
                               json={'store_codes': codes})

    def revoke(self, store_id, subject=PAT):
        return self.client.delete('/api/inventory/access', headers=self.headers('admin'),
                                  json={'auth0_sub': subject, 'store_id': store_id})

    def today(self, code='DT'):
        return self.client.get(f'/api/today?store_code={code}', headers=self.headers('staff:pat')).status_code

    def test_an_admin_scheduling_someone_at_a_store_also_lets_them_operate_there(self):
        self.assertEqual(self.today(), 403)
        saved = self.put(['DT'])
        self.assertEqual(saved.status_code, 200, saved.get_json())
        self.assertEqual(saved.get_json(), {'employee_id': self.pat, 'stores': ['DT'],
                                            'operations_store_ids': [self.store_id]})
        self.assertEqual(self.rows('employee_stores'), [self.store_id])
        self.assertEqual(self.rows('inventory_access'), [self.store_id])
        self.assertEqual(self.today(), 200)
        self.assertEqual(self.today('MK'), 403)
        # 库存查看 is its own rule and is never given along.
        self.assertEqual(self.rows('inventory_viewers'), [])

    def test_saving_again_changes_nothing(self):
        for _ in range(3):
            self.assertEqual(self.put(['DT', 'MK']).status_code, 200)
        self.assertEqual(self.rows('employee_stores'), [self.store_id, self.mk])
        self.assertEqual(self.rows('inventory_access'), [self.store_id, self.mk])
        with closing(self.connect()) as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM inventory_access').fetchone()[0], 2)

    def test_no_save_takes_a_grant_a_view_tick_or_a_shift_away_on_its_own(self):
        with closing(self.connect()) as con:
            # 只操作 at MK (a grant with no schedule), 库存查看 at both stores, a coming shift at DT, and
            # someone else's grants.
            con.execute('INSERT INTO inventory_access(auth0_sub, store_id) VALUES (?, ?)', (PAT, self.mk))
            con.executemany('INSERT INTO inventory_access(auth0_sub, store_id) VALUES (?, ?)',
                            [('auth0|lee', self.store_id), ('popcore:website', self.store_id)])
            con.executemany('INSERT INTO inventory_viewers(auth0_sub, store_id) VALUES (?, ?)',
                            [(PAT, self.store_id), (PAT, self.mk)])
            con.execute("""INSERT INTO shifts(employee_id, date, start_time, end_time, assigned_by, store_id)
                           VALUES (?, '2099-01-05', '12:00', '20:00', 'auth0|admin', ?)""", (self.pat, self.store_id))
            con.commit()
        others = lambda: (self.rows('inventory_access', 'auth0|lee'), self.rows('inventory_access', 'popcore:website'))
        self.assertEqual(self.put(['DT']).status_code, 200)
        self.assertEqual(self.rows('inventory_access'), [self.store_id, self.mk])
        # Off the schedule everywhere: both grants, both 库存查看 ticks and the shift stay.
        emptied = self.put([])
        self.assertEqual(emptied.get_json(), {'employee_id': self.pat, 'stores': [], 'operations_store_ids': []})
        self.assertEqual(self.rows('employee_stores'), [])
        self.assertEqual(self.rows('inventory_access'), [self.store_id, self.mk])
        self.assertEqual(self.rows('inventory_viewers'), [self.store_id, self.mk])
        self.assertEqual(self.rows('shifts'), [self.store_id])
        self.assertEqual(others(), ([self.store_id], [self.store_id]))
        self.assertEqual(self.today(), 200)

    def test_a_managers_save_stays_schedule_only(self):
        with closing(self.connect()) as con:
            con.execute('INSERT INTO inventory_access(auth0_sub, store_id) VALUES (?, ?)', (PAT, self.mk))
            con.commit()
        saved = self.put(['DT'], role='manager')
        self.assertEqual(saved.status_code, 200, saved.get_json())
        # The answer is what it always was: grants are the admin's to read.
        self.assertEqual(saved.get_json(), {'employee_id': self.pat, 'stores': ['DT']})
        self.assertEqual(self.rows('employee_stores'), [self.store_id])
        self.assertEqual(self.rows('inventory_access'), [self.mk])
        self.assertEqual(self.today(), 403)

    def test_staff_and_the_store_computer_cannot_save_stores(self):
        before = self.snapshot(TABLES)
        for role in ('viewer', 'staff'):
            self.assertEqual(self.put(['DT'], role=role).status_code, 403)
        self.assertEqual(self.snapshot(TABLES), before)

    def test_a_refused_save_changes_nothing(self):
        self.put(['DT'])
        before = self.snapshot(TABLES)
        self.assertEqual(self.put(['DT', 'NOPE']).status_code, 400)
        self.assertEqual(self.put('DT').status_code, 400)
        self.assertEqual(self.put(['MK'], employee=999).status_code, 404)
        self.assertEqual(self.snapshot(TABLES), before)

    def test_only_an_account_at_a_store_with_inventory_gets_the_grant(self):
        with closing(self.connect()) as con:
            trainee = con.execute("""INSERT INTO employees(auth0_id, name, is_trainee)
                                     VALUES ('trainee|0f0f', 'Old trainee record', 1)""").lastrowid
            con.execute("INSERT INTO stores(code, name, is_active) VALUES ('NW', 'New store', 1)")
            con.commit()
        self.assertEqual(self.put(['DT'], employee=trainee).get_json()['operations_store_ids'], [])
        self.assertEqual(self.rows('inventory_access', 'trainee|0f0f'), [])
        # A store with no inventory locations has no 门店操作 to give (POST /api/inventory/access refuses it too).
        saved = self.put(['DT', 'NW']).get_json()
        self.assertEqual(saved['stores'], ['DT', 'NW'])
        self.assertEqual(saved['operations_store_ids'], [self.store_id])
        self.assertEqual(self.rows('inventory_access'), [self.store_id])

    def test_the_grant_of_someone_on_the_schedule_there_cannot_be_taken_away_first(self):
        self.put(['DT'])
        refused = self.revoke(self.store_id)
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(refused.get_json()['code'], 'scheduled_here')
        self.assertIn('先取消这家店的排班', refused.get_json()['error'])
        self.assertEqual(self.rows('inventory_access'), [self.store_id])
        self.assertEqual(self.today(), 200)
        # 不在: the schedule first, then the grant.
        self.assertEqual(self.put([]).status_code, 200)
        self.assertEqual(self.revoke(self.store_id).status_code, 200)
        self.assertEqual(self.rows('inventory_access'), [])
        self.assertEqual(self.today(), 403)

    def test_a_grant_without_a_schedule_there_is_still_taken_away(self):
        self.put(['DT'])
        with closing(self.connect()) as con:
            con.executemany('INSERT INTO inventory_access(auth0_sub, store_id) VALUES (?, ?)',
                            [(PAT, self.mk), ('popcore:website', self.store_id), ('popcore:clover-register', self.store_id)])
            con.commit()
        # 只操作 at another store, and the system accounts, which have no employees row.
        self.assertEqual(self.revoke(self.mk).status_code, 200)
        for subject in ('popcore:website', 'popcore:clover-register'):
            self.assertEqual(self.revoke(self.store_id, subject).status_code, 200)
            self.assertEqual(self.rows('inventory_access', subject), [])
        self.assertEqual(self.rows('inventory_access'), [self.store_id])

    def test_the_store_computer_and_a_removed_account_are_not_on_a_schedule(self):
        with closing(self.connect()) as con:
            # A staff account turned into the store computer keeps old 排班 rows; a 查看者 is never 可排班.
            con.execute("INSERT INTO employees(id, auth0_id, name, is_schedulable) VALUES (801, 'auth0|counter', 'Counter', 0)")
            con.execute("INSERT INTO employees(id, auth0_id, name, is_active) VALUES (802, 'auth0|gone', 'Gone', 0)")
            for employee, subject in ((801, 'auth0|counter'), (802, 'auth0|gone')):
                con.execute('INSERT INTO employee_stores(employee_id, store_id) VALUES (?, ?)', (employee, self.store_id))
                con.execute('INSERT INTO inventory_access(auth0_sub, store_id) VALUES (?, ?)', (subject, self.store_id))
            con.commit()
        for subject in ('auth0|counter', 'auth0|gone'):
            self.assertEqual(self.revoke(self.store_id, subject).status_code, 200, subject)
            self.assertEqual(self.rows('inventory_access', subject), [])
        with closing(self.connect()) as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM employee_stores WHERE employee_id IN (801, 802)').fetchone()[0], 2)

    def test_the_activity_line_says_the_grant_came_with_the_schedule(self):
        self.put(['DT'])
        with closing(self.connect()) as con:
            row = con.execute("""SELECT changes FROM activity_log WHERE endpoint='users.put_employee_stores'
                                 ORDER BY id DESC LIMIT 1""").fetchone()
        fields = {(record['type'], field['label'], field['before'], field['after'])
                  for record in json.loads(row['changes'])['records'] for field in record['fields']}
        self.assertEqual(fields, {('employee', '门店 Stores', None, 'DT'),
                                  ('access', '门店操作权限 Store access', None, 'DT')})
        self.assertNotIn(PAT, row['changes'])
