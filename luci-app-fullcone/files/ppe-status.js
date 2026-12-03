'use strict';

'require view';
'require fs';
'require ui';

return view.extend({
	load: function() {
		return fs.exec('/usr/sbin/ppe-status', []).then(function(res) {
			return (res && res.stdout) ? String(res.stdout) : '';
		}).catch(function(err) {
			return '读取失败: ' + err;
		});
	},

	render: function(out) {
		var self = this;

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('PPE 硬件卸载状态')),
			E('div', { 'class': 'cbi-map-descr' }, _(
				'直接读内核 debugfs，不做任何推测：npu_attached=1 才代表 NPU 已接管；' +
				'bridge_dbg 里的 l2hit/commit 只有持续增长，才说明桥接帧真被写进 PPE 表并命中。'
			)),
			E('div', { 'class': 'cbi-section' }, [
				E('pre', {
					'style': 'white-space:pre-wrap;word-break:break-all;font-size:12px;line-height:1.5;',
					'id': 'ppe-status-out'
				}, out || '(无输出)'),
				E('div', { 'class': 'cbi-page-actions' }, [
					E('button', {
						'class': 'btn cbi-button cbi-button-action',
						'click': ui.createHandlerFn(self, function() {
							return fs.exec('/usr/sbin/ppe-status', []).then(function(res) {
								var el = document.getElementById('ppe-status-out');
								if (el)
									el.textContent = (res && res.stdout) ? String(res.stdout) : '(无输出)';
							});
						})
					}, _('刷新')),
					E('span', { 'style': 'margin-left:1em;color:#666;' }, _('数据来自 /sys/kernel/debug/ppe')),
				])
			])
		]);
	},

	handleSave: null,
	handleSaveApply: null,
	handleReset: null
});