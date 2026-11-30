'use strict';

'require view';
'require fs';
'require ui';

return view.extend({
	load: function() {
		return fs.exec('/usr/sbin/fullcone', [ 'status' ]).then(function(res) {
			return (res && res.code === 0) ? String(res.stdout || '').trim() : 'unknown';
		}).catch(function() {
			return 'unknown';
		});
	},

	render: function(state) {
		var self = this;
		var on = (state === 'on');
		var unknown = (state !== 'on' && state !== 'off');

		var badge = unknown
			? E('span', { 'class': 'label' }, _('未知'))
			: (on ? E('span', { 'class': 'label success' }, _('已开启')) :
			        E('span', { 'class': 'label' }, _('已关闭')));

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('全锥形 NAT（Fullcone）')),
			E('div', { 'class': 'cbi-map-descr' }, _(
				'本固件的防火墙已内置 fullcone 支持：开启后 WAN 的地址转换用 fullcone 取代普通 masq（端口限制锥），' +
				'仅作用于 IPv4；关闭则回退 masq。注意全锥更开放——映射建立后任何外部主机都能往该端口发包。'
			)),
			E('div', { 'class': 'cbi-section' }, [
				E('div', { 'class': 'cbi-value' }, [
					E('label', { 'class': 'cbi-value-title' }, _('当前状态')),
					E('div', { 'class': 'cbi-value-field' }, badge)
				]),
				E('div', { 'class': 'cbi-page-actions' }, [
					E('button', {
						'class': 'btn cbi-button ' + (on ? 'cbi-button-reset' : 'cbi-button-apply'),
						'click': ui.createHandlerFn(self, function() {
							return fs.exec('/usr/sbin/fullcone', [ on ? 'off' : 'on' ]).then(function() {
								window.location.reload();
							});
						})
					}, on ? _('关闭全锥 NAT') : _('开启全锥 NAT'))
				])
			])
		]);
	},

	handleSave: null,
	handleSaveApply: null,
	handleReset: null
});
