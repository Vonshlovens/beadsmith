'use strict';

const $ = (selector) => document.querySelector(selector);
const view = $('#screen');
const notice = $('#notice');
let csrf, expiry, snapshot;
let tab = 'projects';

// Labels, identifiers and diagnostics are text, never markup or selectors.
function element(tag, ...children) {
	const node = document.createElement(tag);
	node.append(...children);
	return node;
}
function group(className, ...children) {
	const node = element('div', ...children);
	node.className = className;
	return node;
}
function button(label, click, className = '') {
	const node = element('button', label);
	node.type = 'button';
	node.className = className;
	node.onclick = click;
	return node;
}
function show(...children) {
	notice.textContent = '';
	view.replaceChildren(...children);
	$('#identity').textContent = snapshot ? `${snapshot.host} · operator` : '';
	$('#logout').hidden = $('nav').hidden = !csrf;
	$('#connect').hidden = !snapshot;
	for (const id of ['projects', 'env'])
		$('#' + id).setAttribute('aria-pressed', String(tab === id));
	$('h1').focus({ preventScroll: true });
	window.scrollTo(0, 0);
}
function panel(title, description, ...body) {
	show(element('section', element('h2', title), element('p', description), ...body));
}
function field(name, type, label) {
	const input = element('input');
	Object.assign(input, { name, type, required: true, autocomplete: 'off' });
	return type === 'checkbox' ? element('label', input, label) : element('label', label, input);
}
function confirmForm(label, getMessage, fields = [], extras = []) {
	const submit = element('button', label);
	submit.className = 'primary';
	const form = element(
		'form',
		...fields,
		field('token', 'password', csrf ? 'Re-enter operator token' : 'Operator token'),
		group('actions', submit, ...extras)
	);
	form.autocomplete = 'off';
	form.onsubmit = (event) => {
		event.preventDefault();
		const values = Object.fromEntries(new FormData(form));
		form.elements.token.value = '';
		request({ ...getMessage(values), token: values.token });
	};
	return form;
}
function signIn() {
	clearTimeout(expiry);
	csrf = snapshot = null;
	panel(
		'Operator sign-in',
		'Use your private SSH tunnel. Sign in again after 15 minutes or a page reload.',
		confirmForm('Sign in', () => ({ op: 'login' }))
	);
}
async function request(message) {
	if (document.body.inert) return;
	document.body.inert = true;
	notice.className = '';
	notice.textContent = 'Contacting access service…';
	const session = csrf;
	try {
		const response = await fetch('/api', {
			method: 'POST',
			headers: { 'Content-Type': 'application/json', 'X-CSRF': csrf || 'login' },
			body: JSON.stringify(message),
			redirect: 'error',
			signal: AbortSignal.timeout(35000)
		});
		const result = await response.json();
		if (csrf !== session) return;
		if (!response.ok) {
			if (response.status === 401) signIn();
			notice.className = 'bad';
			notice.textContent = result.error || 'Request refused. Refresh before retrying.';
			return;
		}
		if (message.op === 'login') {
			csrf = result.csrf;
			expiry = setTimeout(() => {
				signIn();
				notice.textContent = 'Session expired.';
			}, result.ttl * 1000);
			tab = 'projects';
		} else if (message.op === 'logout') {
			signIn();
			return;
		} else if (message.op === 'status') {
			snapshot = result;
			list();
			return;
		}
	} catch {
		notice.className = 'bad';
		notice.textContent =
			'Could not confirm the result. Check the SSH tunnel and refresh before retrying.';
		return;
	} finally {
		document.body.inert = false;
		if (message.op === 'logout' && csrf) {
			signIn();
			notice.textContent = 'Console locked. Could not confirm server sign-out.';
		}
		(view.querySelector('input[type=password]') || $('h1')).focus({ preventScroll: true });
	}
	await refresh();
	if (snapshot && message.op !== 'login') {
		notice.textContent =
			message.op === 'approve'
				? 'Approved. Retry the request from the connector, then refresh.'
				: 'Access updated.';
	}
}
function refresh() {
	snapshot = null;
	show();
	return request({ op: 'status' });
}
const createRules = { auto: 'Automatic', approval: 'Approval', deny: 'Deny' };
const attachRules = { bound: 'Bound projects', approval: 'Approval', deny: 'Deny' };
// The helper keeps an approved binding pending until the connector retries.
function awaitingRetry(binding) {
	return binding.status === 'pending' && binding.reason === 'Approved. Retry bd init.';
}
function list() {
	if (!snapshot) return refresh();
	if (tab === 'env') {
		const rows = snapshot.environments.map((e) => {
			const row = group(
				'bar env',
				element(
					'div',
					element('strong', e.label),
					element('small', `${e.kind} · ${e.id}`),
					element(
						'small',
						`${e.status} · Create: ${createRules[e.create]} · Attach: ${attachRules[e.attach]}`
					)
				)
			);
			if (e.status !== 'revoked')
				row.append(button(e.status === 'pending' ? 'Review' : 'Edit access', () => rules(e)));
			return row;
		});
		show(
			...rows,
			element(
				'p',
				rows.length
					? 'Rules apply to the identity shown. Unlisted identities have no access.'
					: 'No environments yet. Connect Amp or pair a device to get started.'
			)
		);
		return;
	}
	const rows = snapshot.bindings
		.toSorted((a, b) => b.updated - a.updated)
		.map((b) => {
			const env = snapshot.environments.find((e) => e.id === b.env);
			const status = element(
				'span',
				{
					ready: '● Ready',
					pending: awaitingRetry(b) ? 'Awaiting retry' : 'Pending',
					revoked: 'Revoked',
					failed: 'Failed',
					quarantine: 'Quarantined'
				}[b.status]
			);
			status.className = {
				ready: 'ok',
				pending: 'wait',
				revoked: 'bad',
				failed: 'bad',
				quarantine: 'bad'
			}[b.status];
			const action =
				b.status === 'pending' && !awaitingRetry(b)
					? 'Review'
					: ['failed', 'quarantine'].includes(b.status)
						? 'Diagnose'
						: 'Details';
			return group(
				'row',
				element('div', element('strong', b.label), element('small', b.ref)),
				element(
					'div',
					env?.label || 'Unlisted',
					element('small', b.env.length > 32 ? `${b.env.slice(0, 16)}…${b.env.slice(-8)}` : b.env)
				),
				element(
					'div',
					status,
					element('small', new Date(b.updated * 1000).toLocaleString()),
					b.status === 'pending' && b.reason ? element('small', b.reason) : ''
				),
				button(action, () => details(b, env))
			);
		});
	show(
		group(
			'row head',
			element('div', 'Project'),
			element('div', 'Environment'),
			element('div', 'Last activity')
		),
		...rows,
		element(
			'p',
			rows.length
				? 'Access follows the verified environment. Project names are labels.'
				: 'No project bindings. Connect an environment and request access from its connector.'
		)
	);
}
function select(name, label, options, current) {
	const node = element('select');
	node.name = name;
	for (const [value, text] of Object.entries(options))
		node.add(new Option(text, value, false, value === current));
	return element('label', label, node);
}
function rules(e) {
	const pending = e.status === 'pending';
	const pairing = pending && e.kind === 'device';
	const fields = [];
	if (pairing)
		fields.push(
			element('pre', `Device fingerprint: ${e.fingerprint}`),
			field('matches', 'checkbox', 'I verified this fingerprint in my terminal.'),
			field('code', 'text', 'Pairing code from your terminal')
		);
	fields.push(
		group(
			'fields',
			select('create', 'Create projects', createRules, e.create),
			select('attach', 'Attach to projects', attachRules, e.attach)
		),
		element(
			'p',
			'Choose Bound projects to allow linked projects. Denying attachment also blocks new projects. Saving rules invalidates current grants.'
		)
	);
	panel(
		e.label,
		`${e.id} · ${e.kind === 'device' ? 'Processes with this device key share its grants.' : 'Signed Amp identity. Each project is isolated.'}`,
		confirmForm(
			pending ? 'Connect environment' : 'Save rules',
			({ create, attach, code }) => ({
				op: 'policy',
				env: e.id,
				create,
				attach,
				code: code || '',
				fingerprint: pairing ? e.fingerprint : ''
			}),
			fields,
			[
				button('Cancel', list),
				button(pending ? 'Reject' : 'Revoke environment', () => decision('revoke', e), 'danger')
			]
		)
	);
}
function details(b, e) {
	const actions = group('actions', button('Back', list));
	const info = [element('strong', `${b.status} · ${new Date(b.updated * 1000).toISOString()}`)];
	if (b.reason) info.push(group('note', b.reason));
	if (['failed', 'quarantine'].includes(b.status))
		info.push(
			element(
				'p',
				'Verify the checkout, environment and project reference. Preserve local work and resolve the cause before retrying from the connector. Do not force initialization.'
			)
		);
	if (e && e.status !== 'revoked' && b.ref) {
		if (b.status === 'pending' && !awaitingRetry(b)) {
			if (e.status === 'active')
				actions.prepend(button('Approve access', () => decision('approve', e, b), 'primary'));
			else
				actions.prepend(
					button('Review environment', () => {
						tab = 'env';
						rules(e);
					})
				);
			actions.append(button('Deny', () => decision('deny', e, b), 'danger'));
		} else if (b.status !== 'revoked')
			actions.append(button('Revoke access', () => decision('revoke', e, b), 'danger'));
	}
	panel(`${b.label} / ${b.ref}`, `${e?.label || 'Unlisted'} · ${b.env}`, ...info, actions);
}
function decision(op, e, b) {
	const label = {
		approve: 'Approve access',
		deny: 'Deny request',
		revoke: b ? 'Revoke access' : 'Revoke environment'
	}[op];
	panel(
		`${label}?`,
		`${e.label} · ${e.id}`,
		group(
			'note',
			b
				? `Project: ${b.label} / ${b.ref}\nConfirm the environment and project reference. This affects only this binding.`
				: 'Block this identity across all its projects, including pending requests.',
			e.fingerprint ? `\nFingerprint: ${e.fingerprint}` : ''
		),
		confirmForm(
			label,
			() => ({ op, env: e.id, ref: b?.ref ?? '' }),
			[],
			[button('Cancel', () => (b ? details(b, e) : rules(e)))]
		)
	);
}
function connect() {
	tab = 'env';
	panel(
		'Connect an environment',
		'Install the connector in the environment or its project template.',
		group(
			'bar env',
			element(
				'div',
				element('strong', 'Amp'),
				element('small', 'Signed project and user identity')
			),
			button('Connect Amp', () => instructions(true))
		),
		group(
			'bar env',
			element(
				'div',
				element('strong', 'Local terminal'),
				element('small', 'Codex, Claude Code or another local CLI')
			),
			button('Pair device', () => instructions(false))
		),
		group('actions', button('Cancel', list))
	);
}
function instructions(amp) {
	panel(
		amp ? 'Connect Amp' : 'Pair a terminal',
		amp
			? 'The host must allow this Amp identity first. In the orb, run the installed connector and request the first project binding.'
			: 'Run this on the device in your own terminal, outside the agent chat. Only approve a pairing you started.',
		element(
			'pre',
			amp ? `Host: ${snapshot.host}\nAudience: ${snapshot.audience}\n\nbd init` : 'beadsmith pair'
		),
		element(
			'p',
			amp
				? 'Refresh environments, verify the identity and set its rules. Retry bd init in the orb, then refresh Projects to review any pending request.'
				: 'Refresh environments, open the pending device and compare its fingerprint before entering the pairing code.'
		),
		group('actions', button('Refresh environments', refresh, 'primary'), button('Back', connect))
	);
}
$('#projects').onclick = () => {
	tab = 'projects';
	list();
};
$('#env').onclick = () => {
	tab = 'env';
	list();
};
$('#refresh').onclick = refresh;
$('#connect').onclick = connect;
$('#logout').onclick = () => request({ op: 'logout' });
window.addEventListener('pagehide', signIn);
signIn();
