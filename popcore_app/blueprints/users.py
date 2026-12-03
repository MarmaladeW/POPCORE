"""
blueprints/users.py — user management (Auth0 Management API) + hidden image serving.
"""
import datetime as _dt
import os
import re
import urllib.parse
from flask import Blueprint, request, jsonify, send_from_directory

_HEX_RE = re.compile(r'^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$')


def _is_valid_hex(color: str) -> bool:
    return bool(_HEX_RE.match(color))

from db import get_db, HIDDEN_IMG_DIR
import people
import ranks
from checkout_access import business_date
from auth import (
    login_required, role_required,
    ROLE_CLAIM, ROLE_HIERARCHY, AUTH0_MGMT_CLIENT_ID, AUTH0_MGMT_CLIENT_SECRET,
    AUTH0_CONNECTION,
    _mgmt_get, _mgmt_post, _mgmt_patch, _mgmt_delete, _get_role_map,
)

bp = Blueprint('users', __name__)

_ORDER = ['admin', 'manager', 'staff', 'viewer']


def _fetch_role_member_ids(role_id: str):
    """Return the user_ids holding role_id, or None if Auth0 could not be reached."""
    for _ in range(2):
        try:
            resp = _mgmt_get(f'roles/{role_id}/users', params={'per_page': 100})
            if resp.ok:
                return [u['user_id'] for u in resp.json()]
        except Exception:
            pass
    return None


# ─── Serve hidden images (stored outside static/) ────────────────────────────

@bp.route('/hidden_imgs/<path:filename>')
@login_required
def serve_hidden_img(filename):
    safe = os.path.normpath(filename).lstrip(os.sep)
    return send_from_directory(HIDDEN_IMG_DIR, safe)


# ─── User Management API (Admin only) ─────────────────────────────────────────

@bp.route('/api/users')
@role_required('admin')
def list_users():
    if not AUTH0_MGMT_CLIENT_ID or not AUTH0_MGMT_CLIENT_SECRET:
        return jsonify({'error': 'Auth0 Management API not configured on this server'}), 503
    try:
        resp = _mgmt_get('users', params={
            'q': f'identities.connection:"{AUTH0_CONNECTION}"',
            'search_engine': 'v3',
            'fields': 'user_id,username,nickname,blocked,created_at,last_login',
            'include_fields': 'true',
            'per_page': 100,
        })
    except Exception as exc:
        return jsonify({'error': f'Auth0 Management API request failed: {exc}'}), 502
    if not resp.ok:
        return jsonify({'error': 'Failed to fetch users from Auth0'}), 502
    users = resp.json()

    # Resolve each user's highest role with one query per role (4 total)
    # instead of one query per user — the old N+1 pattern hit Auth0 rate
    # limits and silently misreported affected users as viewer.
    try:
        role_map = _get_role_map()
    except Exception as exc:
        return jsonify({'error': f'Failed to fetch roles from Auth0: {exc}'}), 502

    role_by_user: dict = {}
    for role_name in reversed(_ORDER):          # lowest first, higher overwrites
        role_id = role_map.get(role_name)
        if not role_id:
            continue
        member_ids = _fetch_role_member_ids(role_id)
        if member_ids is None:
            return jsonify({'error': f'Failed to fetch {role_name} role members from Auth0'}), 502
        for member_id in member_ids:
            role_by_user[member_id] = role_name
    # Accounts Auth0 really gives the viewer role (an account with no role only shows as one).
    viewers = {uid for uid, name in role_by_user.items() if name == 'viewer'}

    # Ranks (owner, 2026-11-19) live on the employees row; people are listed 店长 first (ranks.py).
    con = get_db()
    rank_by_user = {row[0]: row[1] for row in con.execute('SELECT auth0_id, rank FROM employees')}
    result = []
    for u in users:
        uid = u['user_id']
        role = role_by_user.get(uid, 'viewer')
        result.append({
            'id':         uid,
            'username':   u.get('username') or u.get('nickname') or uid,
            'role':       role,
            # Only staff and managers carry a rank; a viewer or an admin never does.
            'rank':       rank_by_user.get(uid) if role in ('staff', 'manager') else None,
            'is_active':  0 if u.get('blocked') else 1,
            'created_at': u.get('created_at', ''),
            'last_login': u.get('last_login', ''),
        })
    # The upgrade gave a rank to everyone marked 培训中 or 转正 without knowing their Auth0 role: an admin or a viewer
    # keeps none, so they never count as staff (员工折扣 eligibility, rank order).
    rankless = [user['id'] for user in result if user['role'] in ('admin', 'viewer') and rank_by_user.get(user['id'])]
    if rankless:
        con.execute(f"UPDATE employees SET rank=NULL WHERE auth0_id IN ({','.join('?' * len(rankless))})", rankless)
        con.commit()
    # A viewer made before the store computer change (owner, 2026-11-24) may still be offered for shifts.
    on_schedule = [user['id'] for user in result if user['id'] in viewers]
    if on_schedule:
        con.execute(f'''UPDATE employees SET is_schedulable=0
                        WHERE is_schedulable=1 AND auth0_id IN ({','.join('?' * len(on_schedule))})''', on_schedule)
        con.commit()
    order = {rank: index for index, rank in enumerate(ranks.RANKS)}
    role_order = {'admin': -1, 'viewer': len(ranks.RANKS) + 1}
    result.sort(key=lambda user: (role_order.get(user['role'], order.get(user['rank'], len(ranks.RANKS))),
                                  user['username'].lower()))
    return jsonify(result)


@bp.route('/api/users', methods=['POST'])
@role_required('admin')
def create_user():
    if not AUTH0_MGMT_CLIENT_ID or not AUTH0_MGMT_CLIENT_SECRET:
        return jsonify({'error': 'Auth0 Management API not configured on this server'}), 503
    data     = request.get_json() or {}
    username = (data.get('username') or '').strip()
    password = (data.get('password') or '').strip()
    role     = (data.get('role') or 'viewer').strip()
    rank     = data.get('rank')
    trainee_id = data.get('trainee_id')
    # A rank sets the role (owner, 2026-11-19; ranks.py).
    if rank is not None:
        if rank not in ranks.RANKS:
            return jsonify({'error': '无效职位 Unknown rank'}), 400
        role = ranks.RANK_ROLE[rank]
    if not username or not password:
        return jsonify({'error': '用户名和密码必填'}), 400
    if len(password) < 8:
        return jsonify({'error': '密码至少8位'}), 400
    if role not in ROLE_HIERARCHY:
        return jsonify({'error': '无效角色'}), 400
    if trainee_id is not None:
        if type(trainee_id) is not int or trainee_id <= 0:
            return jsonify({'error': 'Invalid trainee'}), 400
        con = get_db()
        trainee = con.execute(
            'SELECT id FROM employees WHERE id = ? AND is_active = 1 AND is_trainee = 1',
            (trainee_id,),
        ).fetchone()
        if not trainee:
            con.close()
            return jsonify({'error': 'Trainee not found'}), 404

    try:
        create_resp = _mgmt_post('users', json={
            'connection':     AUTH0_CONNECTION,
            'username':       username,
            'email':          f'{username}@popcore.internal',
            'password':       password,
            'email_verified': True,
        })
    except Exception as exc:
        return jsonify({'error': f'Auth0 Management API request failed: {exc}'}), 502
    if not create_resp.ok:
        err = create_resp.json().get('message', 'Create failed')
        code = 409 if ('already exists' in err.lower() or create_resp.status_code == 409) else 502
        return jsonify({'error': f'用户名 {username} 已存在' if code == 409 else err}), code

    user_id = create_resp.json()['user_id']

    # Import schedule helper here to avoid circular import
    from blueprints.schedule import _get_or_create_employee
    con = get_db()
    if trainee_id is None:
        _get_or_create_employee(con, user_id, name=username, email=f'{username}@popcore.internal')
        _schedulable_for_role(con, user_id, role)
    else:
        updated = con.execute('''UPDATE employees SET auth0_id = ?, email = ?, is_trainee = 0
            WHERE id = ? AND is_active = 1 AND is_trainee = 1''',
            (user_id, f'{username}@popcore.internal', trainee_id))
        con.commit()
        if updated.rowcount != 1:
            con.close()
            return jsonify({'error': 'Account created in Auth0, but trainee promotion was not saved. Contact an administrator before retrying.'}), 409
    # The connection stays open: it is this request's one connection (get_db), and _save_rank below uses it again.
    # Closing it here made every account added with a position fail after Auth0 had made it (popcore-work#88).

    # Assign the requested role, verifying the Auth0 response — a swallowed
    # failure here used to leave the account silently created as viewer.
    assigned = False
    try:
        role_map = _get_role_map()
        role_id  = role_map.get(role)
    except Exception:
        role_id = None
    if role_id:
        for _ in range(2):
            try:
                assign_resp = _mgmt_post(
                    f'users/{urllib.parse.quote(user_id, safe="")}/roles',
                    json={'roles': [role_id]},
                )
                if assign_resp.ok:
                    assigned = True
                    break
            except Exception:
                pass
    if rank is not None:
        _save_rank(user_id, rank)
    warning = None
    if not assigned and role != 'viewer':
        warning = (f'用户已创建，但角色 {role} 分配失败，请在"编辑"中重新设置角色 / '
                   f'User created, but assigning the {role} role failed — set it again via Edit.')
    return jsonify({'ok': True, 'id': user_id, 'warning': warning}), 201


def _schedulable_for_role(con, auth0_id, role, was_viewer=False):
    """A 查看者 Viewer is the store computer's account (owner, 2026-11-24: "no need for shift"): it is never offered for
    shifts. An account that stops being a viewer can be scheduled again."""
    if role == 'viewer':
        con.execute('UPDATE employees SET is_schedulable=0 WHERE auth0_id=?', (auth0_id,))
    elif was_viewer:
        con.execute('UPDATE employees SET is_schedulable=1 WHERE auth0_id=?', (auth0_id,))
    else:
        return
    con.commit()


def _save_rank(auth0_id, rank):
    """Keep a person's rank on their employees row (made now if they have not signed in yet). 培训员工 is 培训中, and 正式员工
    and above are 转正 from the day it was first given, so the schedule's 训/正 marks follow."""
    from blueprints.schedule import _get_or_create_employee
    con = get_db()
    _get_or_create_employee(con, auth0_id)
    if rank == 'trainee':
        con.execute('UPDATE employees SET rank=?, is_training=1, regular_since=NULL WHERE auth0_id=?', (rank, auth0_id))
    elif rank is None:
        con.execute('UPDATE employees SET rank=NULL WHERE auth0_id=?', (auth0_id,))
    else:
        con.execute('''UPDATE employees SET rank=?, is_training=0, regular_since=COALESCE(regular_since, ?)
                       WHERE auth0_id=?''', (rank, business_date(), auth0_id))
    con.commit()


@bp.route('/api/users/<string:uid>', methods=['PATCH'])
@role_required('admin')
def update_user(uid):
    uid_enc = urllib.parse.quote(uid, safe='')
    data    = request.get_json() or {}

    # A rank (owner, 2026-11-19) sets the role: 店长 and 副店长 manager, the others staff (ranks.py). A viewer or an admin
    # has no rank.
    rank = data.get('rank') if 'rank' in data else None
    if 'rank' in data:
        if rank is not None and rank not in ranks.RANKS:
            return jsonify({'error': '无效职位 Unknown rank'}), 400
        if rank is not None:
            data['role'] = ranks.RANK_ROLE[rank]
        elif data.get('role') not in ('viewer', 'admin'):
            return jsonify({'error': 'Only a viewer or an admin has no rank'}), 400
    elif data.get('role') in ('viewer', 'admin'):
        data['rank'] = None

    if 'role' in data:
        if uid == request.jwt_payload.get('sub', ''):
            return jsonify({'error': '不能修改当前登录账户的角色'}), 400
        new_role = data['role']
        if new_role not in ROLE_HIERARCHY:
            return jsonify({'error': '无效角色'}), 400
        # Add the new role before removing old ones and verify every Auth0
        # response — the old remove-then-add flow could strip all roles on a
        # mid-way failure while still reporting success.
        try:
            role_map    = _get_role_map()
            new_role_id = role_map.get(new_role)
            if not new_role_id:
                return jsonify({'error': 'Role not found in Auth0'}), 500
            cur_resp = _mgmt_get(f'users/{uid_enc}/roles')
            if not cur_resp.ok:
                return jsonify({'error': '读取当前角色失败，请重试 / Failed to read current roles'}), 502
            cur_ids  = [r['id'] for r in cur_resp.json()]
            was_viewer = role_map.get('viewer') in cur_ids
            add_resp = _mgmt_post(f'users/{uid_enc}/roles', json={'roles': [new_role_id]})
            if not add_resp.ok:
                return jsonify({'error': '角色更新失败，请重试 / Role update failed'}), 502
            old_ids = [i for i in cur_ids if i != new_role_id]
            if old_ids:
                del_resp = _mgmt_delete(f'users/{uid_enc}/roles', json={'roles': old_ids})
                if not del_resp.ok:
                    return jsonify({'error': '新角色已添加，但移除旧角色失败，请再保存一次 / '
                                             'New role added but removing the old one failed — save again'}), 502
        except Exception as exc:
            return jsonify({'error': f'Auth0 request failed: {exc}'}), 502
        _schedulable_for_role(get_db(), uid, new_role, was_viewer)

    if 'rank' in data:
        _save_rank(uid, data['rank'])

    body = {}
    if 'is_active' in data:
        body['blocked'] = not bool(data['is_active'])
    if data.get('password'):
        if len(data['password']) < 8:
            return jsonify({'error': '密码至少8位'}), 400
        body['password']   = data['password']
        body['connection'] = AUTH0_CONNECTION
    if body:
        resp = _mgmt_patch(f'users/{uid_enc}', json=body)
        if not resp.ok:
            return jsonify({'error': resp.json().get('message', 'Update failed')}), 502
    if 'is_active' in data:
        # Blocking also ends POPCORE access at once (auth refuses inactive employees)
        # and retires the calendar feed URL; unblocking restores access.
        con = get_db()
        if data['is_active']:
            con.execute('UPDATE employees SET is_active = 1 WHERE auth0_id = ?', (uid,))
        else:
            con.execute('UPDATE employees SET is_active = 0, ical_token = NULL WHERE auth0_id = ?', (uid,))
        con.commit()
        con.close()
    return jsonify({'ok': True})


@bp.route('/api/users/<string:uid>', methods=['DELETE'])
@role_required('admin')
def delete_user(uid):
    if uid == request.jwt_payload.get('sub', ''):
        return jsonify({'error': '不能删除当前登录账户'}), 400
    uid_enc = urllib.parse.quote(uid, safe='')
    resp    = _mgmt_delete(f'users/{uid_enc}')
    if not resp.ok and resp.status_code != 404:
        return jsonify({'error': 'Delete failed'}), 502
    con = get_db()
    # The employees row is kept, never deleted: its shifts stay on the schedule for reassignment.
    con.execute('UPDATE employees SET is_active = 0, ical_token = NULL WHERE auth0_id = ?', (uid,))
    con.commit()
    con.close()
    return jsonify({'ok': True})


@bp.route('/api/users/<string:uid>/future-shifts')
@role_required('admin')
def user_future_shifts(uid):
    """Shifts from today on that stay assigned to this user, for the delete confirmation."""
    con = get_db()
    rows = con.execute('''
        SELECT s.id, s.date, s.start_time, s.end_time,
               COALESCE(st.code, '') AS store_code, COALESCE(st.name, '') AS store_name
        FROM shifts s
        JOIN employees e ON e.id = s.employee_id
        LEFT JOIN stores st ON st.id = s.store_id
        WHERE e.auth0_id = ? AND s.date >= ?
        ORDER BY s.date, s.start_time
    ''', (uid, business_date())).fetchall()
    con.close()
    return jsonify({'shifts': [dict(r) for r in rows]})


@bp.route('/api/employees/stores')
@role_required('manager')
def get_employee_stores():
    """Return all active employees with their assigned store codes and color."""
    con = get_db()
    rows = con.execute('''
        SELECT e.id AS employee_id, e.auth0_id, e.name,
               COALESCE(e.color, '#6366f1') AS color,
               e.is_schedulable, e.regular_since, e.is_training, e.rank,
               GROUP_CONCAT(s.code) AS store_codes
        FROM employees e
        LEFT JOIN employee_stores es ON es.employee_id = e.id
        LEFT JOIN stores s ON s.id = es.store_id AND s.is_active = 1
        WHERE e.is_active = 1
        GROUP BY e.id, e.auth0_id, e.name, e.color, e.is_schedulable, e.regular_since, e.is_training, e.rank
        ORDER BY ''' + ranks.order_by('e')).fetchall()
    con.close()
    result = []
    for r in rows:
        codes = sorted(r['store_codes'].split(',')) if r['store_codes'] else []
        result.append({
            'employee_id': r['employee_id'],
            'auth0_id':    r['auth0_id'],
            'name':        r['name'],
            'color':       r['color'],
            'is_schedulable': r['is_schedulable'],
            'regular_since': r['regular_since'],
            'is_training': r['is_training'],
            'rank':        r['rank'],
            'stores':      codes,
        })
    return jsonify(result)


@bp.route('/api/employees/<int:employee_id>/color', methods=['PATCH'])
@role_required('manager')
def patch_employee_color(employee_id):
    data  = request.get_json() or {}
    color = (data.get('color') or '').strip()
    if not _is_valid_hex(color):
        return jsonify({'error': 'color must be a valid hex color (#RGB or #RRGGBB)'}), 400
    con = get_db()
    row = con.execute(
        'SELECT id FROM employees WHERE id = ? AND is_active = 1', (employee_id,)
    ).fetchone()
    if not row:
        con.close()
        return jsonify({'error': 'Employee not found'}), 404
    con.execute('UPDATE employees SET color = ? WHERE id = ?', (color, employee_id))
    con.commit()
    updated = con.execute('SELECT * FROM employees WHERE id = ?', (employee_id,)).fetchone()
    con.close()
    return jsonify(people.public(updated))


@bp.route('/api/employees/<int:employee_id>/schedulable', methods=['PATCH'])
@role_required('manager')
def patch_employee_schedulable(employee_id):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': 'JSON body must be an object'}), 400
    value = data.get('is_schedulable')
    if isinstance(value, bool):
        normalized = int(value)
    elif isinstance(value, int) and value in (0, 1):
        normalized = value
    else:
        return jsonify({'error': 'is_schedulable must be a boolean or 0/1'}), 400

    con = get_db()
    row = con.execute(
        'SELECT id FROM employees WHERE id = ? AND is_active = 1',
        (employee_id,),
    ).fetchone()
    if not row:
        con.close()
        return jsonify({'error': 'Employee not found'}), 404
    con.execute(
        'UPDATE employees SET is_schedulable = ? WHERE id = ?',
        (normalized, employee_id),
    )
    con.commit()
    updated = con.execute(
        'SELECT * FROM employees WHERE id = ?', (employee_id,)
    ).fetchone()
    con.close()
    return jsonify(people.public(updated))


@bp.route('/api/employees/<int:employee_id>/status', methods=['PATCH'])
@role_required('manager')
def patch_employee_status(employee_id):
    """One status per person: none, 培训中 training (shifts show 训), or 转正 regular
    from a date (shifts on or after it show 正). Setting one clears the other."""
    data = request.get_json(silent=True)
    status = data.get('status') if isinstance(data, dict) else None
    if status not in ('none', 'training', 'regular'):
        return jsonify({'error': 'status must be none, training or regular'}), 400
    regular_since = None
    if status == 'regular':
        regular_since = data.get('regular_since')
        try:
            if not isinstance(regular_since, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', regular_since):
                raise ValueError
            _dt.date.fromisoformat(regular_since)
        except ValueError:
            return jsonify({'error': 'regular_since must be a YYYY-MM-DD date for 转正'}), 400

    con = get_db()
    row = con.execute(
        'SELECT id FROM employees WHERE id = ? AND is_active = 1', (employee_id,)
    ).fetchone()
    if not row:
        con.close()
        return jsonify({'error': 'Employee not found'}), 404
    con.execute('UPDATE employees SET is_training = ?, regular_since = ? WHERE id = ?',
                (1 if status == 'training' else 0, regular_since, employee_id))
    # The rank follows (owner, 2026-11-19): 培训中 is 培训员工; 转正 makes a 培训员工 a 正式员工 and keeps a higher rank.
    if status == 'training':
        con.execute("UPDATE employees SET rank='trainee' WHERE id=? AND (rank IS NULL OR rank='regular')", (employee_id,))
    elif status == 'regular':
        con.execute("UPDATE employees SET rank='regular' WHERE id=? AND (rank IS NULL OR rank='trainee')", (employee_id,))
    con.commit()
    updated = con.execute('SELECT * FROM employees WHERE id = ?', (employee_id,)).fetchone()
    con.close()
    return jsonify(people.public(updated))


@bp.route('/api/employees/<int:employee_id>/stores', methods=['PUT'])
@role_required('manager')
def put_employee_stores(employee_id):
    """Replace all store assignments for an employee.

    排班 at a store includes 门店操作 there (owner, 2026-12-02, popcore-work#212): when an admin saves, every store in
    the list also gets the person's 门店操作权限 grant. It only ever adds one: a store taken off the list keeps its
    grant (只操作), which the admin removes on its own. A manager's save stays schedule only.
    """
    data        = request.get_json() or {}
    store_codes = data.get('store_codes', [])
    if not isinstance(store_codes, list):
        return jsonify({'error': 'store_codes must be an array'}), 400

    con = get_db()
    emp = con.execute(
        'SELECT id, auth0_id, is_trainee FROM employees WHERE id = ? AND is_active = 1', (employee_id,)
    ).fetchone()
    if not emp:
        con.close()
        return jsonify({'error': 'Employee not found'}), 404

    store_ids = []
    for code in store_codes:
        row = con.execute(
            'SELECT id FROM stores WHERE code = ? AND is_active = 1', (code,)
        ).fetchone()
        if not row:
            con.close()
            return jsonify({'error': f'Invalid store code: {code}'}), 400
        store_ids.append(row['id'])

    con.execute('DELETE FROM employee_stores WHERE employee_id = ?', (employee_id,))
    for sid in store_ids:
        con.execute(
            'INSERT INTO employee_stores (employee_id, store_id) VALUES (?, ?)',
            (employee_id, sid)
        )
    # Only an account can hold a grant (an old schedule-only trainee record has none), and only at a store with
    # inventory locations, as POST /api/inventory/access requires.
    admin = request.jwt_payload.get(ROLE_CLAIM) == 'admin'
    if admin and emp['auth0_id'] and not emp['is_trainee']:
        for sid in store_ids:
            con.execute('''INSERT OR IGNORE INTO inventory_access(auth0_sub, store_id)
                           SELECT ?, ? WHERE EXISTS (SELECT 1 FROM inventory_locations
                                                     WHERE store_id = ? AND is_active = 1)''',
                        (emp['auth0_id'], sid, sid))
    con.commit()

    rows = con.execute('''
        SELECT s.code FROM employee_stores es
        JOIN stores s ON s.id = es.store_id
        WHERE es.employee_id = ?
        ORDER BY s.code
    ''', (employee_id,)).fetchall()
    result = {'employee_id': employee_id, 'stores': [r['code'] for r in rows]}
    if admin:
        # The scheduled stores the person can now operate at, so the 员工 page shows the grant without a reload.
        # Grants are an admin's to read (GET /api/inventory/access), so a manager's answer stays as it was.
        result['operations_store_ids'] = [r[0] for r in con.execute('''
            SELECT a.store_id FROM inventory_access a
            JOIN employee_stores es ON es.store_id = a.store_id AND es.employee_id = ?
            WHERE a.auth0_sub = ? ORDER BY a.store_id''', (employee_id, emp['auth0_id']))]
    con.close()
    return jsonify(result)



@role_required('admin')
def cleanup_employees():
    """Deactivate local employee records whose Auth0 account no longer exists."""
    try:
        resp = _mgmt_get('users', params={'per_page': 100, 'fields': 'user_id', 'include_fields': 'true'})
        resp.raise_for_status()
        live_ids = {u['user_id'] for u in resp.json()}
    except Exception as exc:
        return jsonify({'error': f'Auth0 lookup failed: {exc}'}), 502
    con = get_db()
    rows = con.execute('SELECT id, auth0_id FROM employees WHERE is_active = 1').fetchall()
    deactivated = []
    for row in rows:
        if row['auth0_id'] not in live_ids:
            con.execute('UPDATE employees SET is_active = 0 WHERE id = ?', (row['id'],))
            deactivated.append(row['auth0_id'])
    con.commit()
    con.close()
    return jsonify({'ok': True, 'deactivated': deactivated, 'count': len(deactivated)})
