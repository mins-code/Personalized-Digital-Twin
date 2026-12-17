"""Student-supplied pending tasks & effort hours routes (PRD §6.4)."""
from __future__ import annotations

from datetime import datetime, timezone
from flask import Blueprint, jsonify, request, session

from db import get_db

tasks_bp = Blueprint('tasks', __name__)

ALLOWED_STATUSES = frozenset({'pending', 'completed'})
MIN_EFFORT_HOURS = 0.25
MAX_EFFORT_HOURS = 200.0


def _get_current_user():
    user_id = session.get('user_id')
    if not user_id:
        return None
    conn = get_db()
    try:
        return conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    finally:
        conn.close()


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def _parse_due_date(raw):
    if raw in (None, ''):
        return None
    text = str(raw).strip()
    try:
        return datetime.strptime(text[:10], '%Y-%m-%d').date().isoformat()
    except ValueError:
        raise ValueError('due_date must use YYYY-MM-DD format.')


def _parse_effort_hours(raw):
    if raw in (None, ''):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        raise ValueError(
            f'estimated_effort_hours must be a number between {MIN_EFFORT_HOURS} and {MAX_EFFORT_HOURS}.'
        )
    if not (MIN_EFFORT_HOURS <= val <= MAX_EFFORT_HOURS):
        raise ValueError(
            f'estimated_effort_hours must be between {MIN_EFFORT_HOURS} and {MAX_EFFORT_HOURS}.'
        )
    return round(val, 2)


def _compute_pending_summary(conn, user_id: int) -> dict:
    pending_rows = conn.execute(
        "SELECT estimated_effort_hours FROM pending_tasks WHERE user_id = ? AND status = 'pending'",
        (user_id,),
    ).fetchall()
    pending_count = len(pending_rows)
    effort_values = [
        float(row['estimated_effort_hours'])
        for row in pending_rows
        if row['estimated_effort_hours'] is not None
    ]
    if pending_count == 0:
        total_effort = 0.0
    elif effort_values:
        total_effort = round(sum(effort_values), 1)
    else:
        total_effort = None
    return {
        'pending_count': pending_count,
        'confirmed_pending_task_count': pending_count,
        'estimated_pending_effort_hours': total_effort,
    }


@tasks_bp.route('/api/tasks', methods=['GET', 'POST'])
def tasks_collection():
    user = _get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    if request.method == 'POST':
        data = request.json or {}
        try:
            title = str(data.get('title') or '').strip()[:180]
            if not title:
                raise ValueError('Task title is required.')
            subject = str(data.get('subject') or '').strip()[:100] or None
            due_date = _parse_due_date(data.get('due_date'))
            effort = _parse_effort_hours(data.get('estimated_effort_hours'))
        except ValueError as exc:
            conn.close()
            return jsonify({'error': str(exc)}), 400

        try:
            cur = conn.execute('''
                INSERT INTO pending_tasks (user_id, title, subject, due_date, estimated_effort_hours, status)
                VALUES (?, ?, ?, ?, ?, 'pending')
            ''', (user['id'], title, subject, due_date, effort))
            task_id = cur.lastrowid
            row = conn.execute('SELECT * FROM pending_tasks WHERE id = ?', (task_id,)).fetchone()
            summary = _compute_pending_summary(conn, user['id'])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        return jsonify({
            'success': True,
            'task_id': task_id,
            'task': dict(row),
            'summary': summary,
            'message': 'Pending task added.',
        }), 201

    status_filter = str(request.args.get('status') or 'all').strip().lower()
    if status_filter not in ('all', 'pending', 'completed'):
        conn.close()
        return jsonify({'error': "status must be 'pending', 'completed', or 'all'."}), 400

    try:
        if status_filter == 'all':
            rows = conn.execute('''
                SELECT * FROM pending_tasks
                WHERE user_id = ?
                ORDER BY CASE WHEN status = 'pending' THEN 0 ELSE 1 END,
                         due_date IS NULL, due_date ASC, id DESC
            ''', (user['id'],)).fetchall()
        else:
            rows = conn.execute('''
                SELECT * FROM pending_tasks
                WHERE user_id = ? AND status = ?
                ORDER BY due_date IS NULL, due_date ASC, id DESC
            ''', (user['id'], status_filter)).fetchall()
        summary = _compute_pending_summary(conn, user['id'])
    finally:
        conn.close()

    return jsonify({
        'tasks': [dict(row) for row in rows],
        'summary': summary,
    })


@tasks_bp.route('/api/tasks/<int:task_id>', methods=['PUT', 'DELETE'])
def task_item(task_id: int):
    user = _get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db()
    existing = conn.execute(
        'SELECT * FROM pending_tasks WHERE id = ? AND user_id = ?',
        (task_id, user['id']),
    ).fetchone()
    if not existing:
        conn.close()
        return jsonify({'error': 'Task not found.'}), 404

    if request.method == 'DELETE':
        try:
            conn.execute('DELETE FROM pending_tasks WHERE id = ? AND user_id = ?', (task_id, user['id']))
            summary = _compute_pending_summary(conn, user['id'])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return jsonify({
            'success': True,
            'deleted_id': task_id,
            'summary': summary,
            'message': 'Task deleted.',
        })

    data = request.json or {}
    try:
        if 'title' in data:
            title = str(data.get('title') or '').strip()[:180]
            if not title:
                raise ValueError('Task title cannot be empty.')
        else:
            title = existing['title']

        if 'subject' in data:
            subject = str(data.get('subject') or '').strip()[:100] or None
        else:
            subject = existing['subject']

        if 'due_date' in data:
            due_date = _parse_due_date(data.get('due_date'))
        else:
            due_date = existing['due_date']

        if 'estimated_effort_hours' in data:
            effort = _parse_effort_hours(data.get('estimated_effort_hours'))
        else:
            effort = existing['estimated_effort_hours']

        if 'status' in data:
            new_status = str(data.get('status') or '').strip().lower()
            if new_status not in ALLOWED_STATUSES:
                raise ValueError("status must be 'pending' or 'completed'.")
        else:
            new_status = existing['status']

        if new_status == 'completed':
            completed_at = existing['completed_at'] if existing['status'] == 'completed' else _utc_now_str()
        else:
            completed_at = None
    except ValueError as exc:
        conn.close()
        return jsonify({'error': str(exc)}), 400

    try:
        conn.execute('''
            UPDATE pending_tasks
            SET title = ?, subject = ?, due_date = ?, estimated_effort_hours = ?,
                status = ?, completed_at = ?
            WHERE id = ? AND user_id = ?
        ''', (title, subject, due_date, effort, new_status, completed_at, task_id, user['id']))
        updated = conn.execute('SELECT * FROM pending_tasks WHERE id = ?', (task_id,)).fetchone()
        summary = _compute_pending_summary(conn, user['id'])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return jsonify({
        'success': True,
        'task': dict(updated),
        'summary': summary,
        'message': 'Task updated.',
    })
