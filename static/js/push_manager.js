(function () {
    'use strict';

    var BANNER_DISMISS_KEY = 'ks_push_banner_dismissed';
    var LOGOUT_CLEANUP_TIMEOUT_MS = 1200;
    var SW_READY_TIMEOUT_MS = 6000;

    function lerConfig() {
        var el = document.getElementById('ks-push-config');
        if (!el) return null;
        return {
            el: el,
            vapidKey: (el.getAttribute('data-vapid-key') || '').trim(),
            receberPush: el.getAttribute('data-receber-push') === '1',
            perfil: (el.getAttribute('data-perfil') || '').trim(),
            swUrl: (el.getAttribute('data-sw-url') || '/sw.js').trim(),
            subscribeUrl: (el.getAttribute('data-subscribe-url') || '/api/push/subscribe/').trim(),
            unsubscribeUrl: (el.getAttribute('data-unsubscribe-url') || '/api/push/unsubscribe/').trim(),
            prefUrl: (el.getAttribute('data-pref-url') || '/atualizar_preferencia_push/').trim(),
            testUrl: (el.getAttribute('data-test-url') || '/api/push/testar/').trim(),
            logoutUrl: (el.getAttribute('data-logout-url') || '/logout/').trim(),
            csrfTokenFallback: (el.getAttribute('data-csrf-token') || '').trim()
        };
    }

    function getCookie(name) {
        if (!document.cookie) return '';
        var parts = document.cookie.split(';');
        for (var i = 0; i < parts.length; i++) {
            var part = parts[i].trim();
            if (part.indexOf(name + '=') === 0) {
                return decodeURIComponent(part.substring(name.length + 1));
            }
        }
        return '';
    }

    function getCsrfToken(cfg) {
        var cookieToken = getCookie('csrftoken');
        if (cookieToken) return cookieToken;
        if (cfg && cfg.csrfTokenFallback) return cfg.csrfTokenFallback;
        var input = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (input && input.value) return input.value;
        var meta = document.querySelector('meta[name="csrf-token"]');
        if (meta && meta.getAttribute('content')) return meta.getAttribute('content');
        return '';
    }

    function urlBase64ToUint8Array(base64String) {
        var padding = '='.repeat((4 - (base64String.length % 4)) % 4);
        var base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
        var rawData = window.atob(base64);
        var outputArray = new Uint8Array(rawData.length);
        for (var i = 0; i < rawData.length; ++i) {
            outputArray[i] = rawData.charCodeAt(i);
        }
        return outputArray;
    }

    function detectarAmbiente() {
        var ua = navigator.userAgent || '';
        var isIOS = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
        var isStandalone = (
            window.navigator.standalone === true ||
            (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches)
        );
        var iosRequiresStandalone = isIOS && !isStandalone;
        var hasSupport = (
            'serviceWorker' in navigator &&
            'PushManager' in window &&
            'Notification' in window
        );
        return {
            isIOS: isIOS,
            isStandalone: isStandalone,
            iosRequiresStandalone: iosRequiresStandalone,
            hasSupport: hasSupport
        };
    }

    function normalizarPath(urlStr) {
        try {
            var parsed = new URL(urlStr, window.location.origin);
            if (parsed.origin !== window.location.origin) return '';
            var path = parsed.pathname || '/';
            return path.length > 1 ? path.replace(/\/+$/, '') : path;
        } catch (e) {
            return '';
        }
    }

    function limparRegistrosLegados() {
        if (!('serviceWorker' in navigator) || typeof navigator.serviceWorker.getRegistrations !== 'function') {
            return;
        }
        try {
            navigator.serviceWorker.getRegistrations().then(function (regs) {
                (regs || []).forEach(function (reg) {
                    try {
                        if (!reg || !reg.scope) return;
                        var parsed = new URL(reg.scope, window.location.origin);
                        if (parsed.origin === window.location.origin && parsed.pathname.endsWith('/static/')) {
                            reg.unregister().catch(function () {});
                        }
                    } catch (innerErr) {
                        // Ignora erro pontual ao verificar escopo legado
                    }
                });
            }).catch(function () {});
        } catch (err) {
            // Limpeza em background nunca bloqueia o fluxo principal
        }
    }

    function aguardarWorkerAtivo(reg, timeoutMs) {
        if (!reg) return Promise.resolve(null);
        if (reg.active && reg.active.state === 'activated') {
            return Promise.resolve(reg);
        }

        var worker = reg.installing || reg.waiting || reg.active;
        if (!worker) {
            return Promise.resolve(reg.active ? reg : null);
        }

        return new Promise(function (resolve) {
            var settled = false;
            var timerId = null;

            function finalizar(resultado) {
                if (settled) return;
                settled = true;
                if (timerId !== null) {
                    clearTimeout(timerId);
                }
                if (worker && typeof worker.removeEventListener === 'function') {
                    worker.removeEventListener('statechange', onStateChange);
                }
                resolve(resultado);
            }

            function onStateChange() {
                if (reg.active && reg.active.state === 'activated') {
                    finalizar(reg);
                    return;
                }
                if (worker.state === 'activated') {
                    finalizar(reg);
                    return;
                }
                if (worker.state === 'redundant') {
                    finalizar(reg.active ? reg : null);
                }
            }

            timerId = setTimeout(function () {
                finalizar(reg.active ? reg : null);
            }, timeoutMs || SW_READY_TIMEOUT_MS);

            if (typeof worker.addEventListener === 'function') {
                worker.addEventListener('statechange', onStateChange);
            }
            onStateChange();
        });
    }

    async function obterRegistration(cfg) {
        if (!('serviceWorker' in navigator)) {
            return { registration: null, error: 'unsupported' };
        }
        var reg = null;
        try {
            var swUrl = (cfg && cfg.swUrl) ? cfg.swUrl : '/sw.js';
            try {
                reg = await navigator.serviceWorker.register(swUrl, { scope: '/' });
            } catch (regErr) {
                console.error('Falha ao registrar Service Worker:', regErr);
                if (typeof navigator.serviceWorker.getRegistration === 'function') {
                    reg = await navigator.serviceWorker.getRegistration('/');
                }
                if (!reg) {
                    return { registration: null, error: 'sw_register_failed' };
                }
            }

            var activeReg = await aguardarWorkerAtivo(reg, SW_READY_TIMEOUT_MS);
            if (activeReg && activeReg.active) {
                limparRegistrosLegados();
                return { registration: activeReg, error: null };
            }

            if (typeof navigator.serviceWorker.getRegistration === 'function') {
                var fallbackReg = await navigator.serviceWorker.getRegistration('/');
                if (fallbackReg && fallbackReg.active) {
                    limparRegistrosLegados();
                    return { registration: fallbackReg, error: null };
                }
            }

            return { registration: null, error: 'sw_activation_timeout' };
        } catch (err) {
            console.error('Falha ao obter registro do Service Worker:', err);
            return { registration: null, error: 'sw_error' };
        }
    }

    async function obterSubscricaoAtual(cfg) {
        var res = await obterRegistration(cfg);
        var reg = res.registration;
        if (!reg || !reg.pushManager) {
            return {
                registration: reg,
                subscription: null,
                swError: res.error || 'sw_unavailable'
            };
        }
        try {
            var sub = await reg.pushManager.getSubscription();
            return { registration: reg, subscription: sub, swError: null };
        } catch (err) {
            console.error('Falha ao consultar subscrição local:', err);
            return { registration: reg, subscription: null, swError: 'subscription_check_failed' };
        }
    }

    async function postJson(url, payload, cfg) {
        return fetch(url, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCsrfToken(cfg)
            },
            body: JSON.stringify(payload || {})
        });
    }

    function initPushManager() {
        var cfg = lerConfig();
        if (!cfg) return;

        var env = detectarAmbiente();
        var state = {
            receberPush: cfg.receberPush,
            busy: false
        };

        async function subscribeCurrentDevice(opts) {
            var interactive = Boolean(opts && opts.interactive);
            if (!env.hasSupport || env.iosRequiresStandalone || !cfg.vapidKey) {
                return { ok: false, reason: 'unsupported' };
            }

            if (Notification.permission === 'denied') {
                return { ok: false, reason: 'denied' };
            }

            if (Notification.permission === 'default') {
                if (!interactive) {
                    return { ok: false, reason: 'permission_required' };
                }
                try {
                    var perm = await Notification.requestPermission();
                    if (perm !== 'granted') {
                        return { ok: false, reason: perm };
                    }
                } catch (err) {
                    console.error('Erro ao solicitar permissão de notificação:', err);
                    return { ok: false, reason: 'error' };
                }
            }

            if (Notification.permission !== 'granted') {
                return { ok: false, reason: 'not_granted' };
            }

            try {
                var regRes = await obterRegistration(cfg);
                var registration = regRes ? regRes.registration : null;
                if (!registration || !registration.pushManager) {
                    return { ok: false, reason: 'sw_unavailable' };
                }

                var convertedVapidKey = urlBase64ToUint8Array(cfg.vapidKey);
                var subscribeOptions = {
                    userVisibleOnly: true,
                    applicationServerKey: convertedVapidKey
                };

                var subscription;
                try {
                    subscription = await registration.pushManager.subscribe(subscribeOptions);
                } catch (error) {
                    if (error && error.name === 'InvalidStateError') {
                        var existingSub = await registration.pushManager.getSubscription();
                        if (!existingSub) {
                            console.error('Falha ao subscrever push:', error);
                            return { ok: false, reason: 'subscribe_error' };
                        }
                        await existingSub.unsubscribe();
                        subscription = await registration.pushManager.subscribe(subscribeOptions);
                    } else {
                        throw error;
                    }
                }

                var response = await postJson(cfg.subscribeUrl, subscription, cfg);
                if (!response.ok) {
                    console.error('Falha ao salvar subscrição push no servidor:', response.status);
                    return { ok: false, reason: 'server_error' };
                }

                state.receberPush = true;
                cfg.el.setAttribute('data-receber-push', '1');
                return { ok: true, subscription: subscription };
            } catch (error) {
                console.error('Falha ao subscrever push:', error);
                return { ok: false, reason: 'error' };
            }
        }

        async function unsubscribeCurrentDevice(opts) {
            var manterPreferencia = Boolean(opts && opts.manterPreferencia);
            var endpoint = '';

            if ('serviceWorker' in navigator && 'PushManager' in window) {
                try {
                    var info = await obterSubscricaoAtual(cfg);
                    if (info.subscription) {
                        endpoint = info.subscription.endpoint || '';
                        try {
                            await info.subscription.unsubscribe();
                        } catch (unsubErr) {
                            console.error('Aviso ao cancelar subscrição local:', unsubErr);
                        }
                    }
                } catch (err) {
                    console.error('Aviso ao consultar subscrição local:', err);
                }
            }

            try {
                var resp = await postJson(
                    cfg.unsubscribeUrl,
                    {
                        endpoint: endpoint,
                        manter_preferencia: manterPreferencia
                    },
                    cfg
                );
                if (!manterPreferencia && resp.ok) {
                    state.receberPush = false;
                    cfg.el.setAttribute('data-receber-push', '0');
                }
                return { ok: resp.ok };
            } catch (err) {
                console.error('Falha ao remover subscrição no servidor:', err);
                return { ok: false };
            }
        }

        async function calcularDiagnostico() {
            if (env.iosRequiresStandalone) {
                return {
                    code: 'ios_standalone',
                    badgeText: 'Requer modo App (iOS)',
                    badgeClass: 'bg-warning text-dark',
                    detail: 'No iPhone/iPad, toque em Compartilhar → Adicionar à Tela de Início e abra pelo ícone instalado para ativar alertas.',
                    checked: false,
                    canToggle: false,
                    canTest: false,
                    dotColor: '#f59e0b'
                };
            }

            if (!env.hasSupport) {
                return {
                    code: 'unsupported',
                    badgeText: 'Sem suporte',
                    badgeClass: 'bg-secondary text-white',
                    detail: 'Este navegador não oferece suporte a notificações WebPush.',
                    checked: false,
                    canToggle: false,
                    canTest: false,
                    dotColor: '#94a3b8'
                };
            }

            if (!cfg.vapidKey) {
                return {
                    code: 'vapid_missing',
                    badgeText: 'Indisponível',
                    badgeClass: 'bg-secondary text-white',
                    detail: 'As notificações push ainda não foram habilitadas no servidor.',
                    checked: false,
                    canToggle: false,
                    canTest: false,
                    dotColor: '#94a3b8'
                };
            }

            if (Notification.permission === 'denied') {
                return {
                    code: 'denied',
                    badgeText: 'Bloqueado no navegador',
                    badgeClass: 'bg-danger text-white',
                    detail: 'As notificações estão bloqueadas. Clique no cadeado ao lado do endereço do site, permita Notificações e recarregue a página.',
                    checked: false,
                    canToggle: false,
                    canTest: false,
                    dotColor: '#ef4444'
                };
            }

            var info = await obterSubscricaoAtual(cfg);
            if (info.swError) {
                return {
                    code: 'sw_error',
                    badgeText: 'Falha no Service Worker',
                    badgeClass: 'bg-danger text-white',
                    detail: 'Não foi possível iniciar o serviço de notificações neste navegador. Recarregue a página e tente novamente.',
                    checked: false,
                    canToggle: true,
                    canTest: false,
                    dotColor: '#ef4444'
                };
            }

            var hasLocalSub = Boolean(info.subscription);

            if (Notification.permission === 'granted' && state.receberPush && hasLocalSub) {
                return {
                    code: 'active',
                    badgeText: 'Ativo neste aparelho',
                    badgeClass: 'bg-success text-white',
                    detail: 'Este dispositivo está pronto para receber alertas em tempo real.',
                    checked: true,
                    canToggle: true,
                    canTest: true,
                    dotColor: '#22c55e'
                };
            }

            if (!state.receberPush) {
                return {
                    code: 'paused',
                    badgeText: 'Pausado na conta',
                    badgeClass: 'bg-secondary text-white',
                    detail: 'Os alertas push estão desativados. Ligue a chave acima para receber notificações neste aparelho.',
                    checked: false,
                    canToggle: true,
                    canTest: false,
                    dotColor: '#94a3b8'
                };
            }

            return {
                code: 'pending',
                badgeText: 'Pendente neste aparelho',
                badgeClass: 'bg-warning text-dark',
                detail: 'Ligue a chave acima para autorizar e vincular este aparelho às notificações.',
                checked: false,
                canToggle: true,
                canTest: false,
                dotColor: '#f59e0b'
            };
        }

        function definirControlesOcupados(mensagem) {
            document.querySelectorAll('[data-push-panel]').forEach(function (panel) {
                var toggle = panel.querySelector('[data-push-toggle]');
                var btnTest = panel.querySelector('[data-push-test-btn]');
                var feedback = panel.querySelector('[data-push-feedback]');

                if (toggle) {
                    toggle.disabled = true;
                }
                if (btnTest) {
                    btnTest.disabled = true;
                }
                if (feedback && typeof mensagem === 'string') {
                    feedback.textContent = mensagem;
                    feedback.classList.remove('d-none', 'text-success', 'text-danger', 'text-muted');
                    if (mensagem) {
                        feedback.classList.add('text-muted');
                    } else {
                        feedback.classList.add('d-none');
                    }
                }
            });
        }

        async function atualizarPaineis(feedbackText, feedbackIsError) {
            var diag;
            try {
                diag = await calcularDiagnostico();
            } catch (err) {
                console.error('Erro ao calcular diagnóstico de notificações:', err);
                diag = {
                    code: 'error',
                    badgeText: 'Erro ao verificar',
                    badgeClass: 'bg-danger text-white',
                    detail: 'Não foi possível verificar o status das notificações. Recarregue a página e tente novamente.',
                    checked: false,
                    canToggle: true,
                    canTest: false,
                    dotColor: '#ef4444'
                };
            }

            document.querySelectorAll('[data-push-dot]').forEach(function (dot) {
                dot.style.backgroundColor = diag.dotColor;
                dot.setAttribute('title', diag.badgeText);
            });

            document.querySelectorAll('[data-push-panel]').forEach(function (panel) {
                var badge = panel.querySelector('[data-push-status-badge]');
                var detail = panel.querySelector('[data-push-status-detail]');
                var toggle = panel.querySelector('[data-push-toggle]');
                var btnTest = panel.querySelector('[data-push-test-btn]');
                var feedback = panel.querySelector('[data-push-feedback]');

                if (badge) {
                    badge.className = 'badge rounded-pill ' + diag.badgeClass;
                    badge.textContent = diag.badgeText;
                }
                if (detail) {
                    detail.textContent = diag.detail;
                }
                if (toggle) {
                    toggle.checked = diag.checked;
                    toggle.disabled = state.busy || !diag.canToggle;
                }
                if (btnTest) {
                    btnTest.disabled = state.busy || !diag.canTest;
                }
                if (feedback && typeof feedbackText === 'string') {
                    feedback.textContent = feedbackText;
                    feedback.classList.remove('d-none', 'text-success', 'text-danger', 'text-muted');
                    if (feedbackText) {
                        feedback.classList.add(feedbackIsError ? 'text-danger' : 'text-success');
                    } else {
                        feedback.classList.add('d-none');
                    }
                }
            });

            return diag;
        }

        function vincularPaineis() {
            document.querySelectorAll('[data-push-panel]').forEach(function (panel) {
                if (panel.dataset.ksPushBound === '1') return;
                panel.dataset.ksPushBound = '1';

                var toggle = panel.querySelector('[data-push-toggle]');
                var btnTest = panel.querySelector('[data-push-test-btn]');

                if (toggle) {
                    toggle.addEventListener('change', async function () {
                        if (state.busy) return;
                        state.busy = true;
                        var desejaAtivar = Boolean(toggle.checked);
                        // Mantém ação 100% síncrona antes de Notification.requestPermission() (gesto do usuário iOS/Safari)
                        definirControlesOcupados(desejaAtivar ? 'Ativando notificações...' : 'Desativando notificações...');

                        var feedbackMsg = '';
                        var feedbackErro = false;
                        try {
                            if (desejaAtivar) {
                                var resOn = await subscribeCurrentDevice({ interactive: true });
                                if (resOn.ok) {
                                    removerBanner();
                                    feedbackMsg = 'Notificações ativadas neste aparelho.';
                                } else if (resOn.reason === 'denied') {
                                    feedbackMsg = 'Permissão negada no navegador. Libere nas configurações do site.';
                                    feedbackErro = true;
                                } else if (resOn.reason === 'default') {
                                    feedbackMsg = 'Autorização cancelada. Ligue a chave novamente quando desejar ativar.';
                                    feedbackErro = true;
                                } else if (resOn.reason === 'sw_unavailable') {
                                    feedbackMsg = 'Service Worker indisponível ou demorou para responder. Recarregue a página e tente novamente.';
                                    feedbackErro = true;
                                } else {
                                    feedbackMsg = 'Não foi possível ativar as notificações agora.';
                                    feedbackErro = true;
                                }
                            } else {
                                var resOff = await unsubscribeCurrentDevice({ manterPreferencia: false });
                                if (resOff.ok) {
                                    feedbackMsg = 'Notificações desativadas para sua conta.';
                                } else {
                                    feedbackMsg = 'Erro ao desativar notificações. Tente novamente.';
                                    feedbackErro = true;
                                }
                            }
                        } catch (err) {
                            console.error('Erro inesperado ao alternar notificações push:', err);
                            feedbackMsg = 'Erro inesperado ao atualizar as notificações. Tente novamente.';
                            feedbackErro = true;
                        } finally {
                            state.busy = false;
                            await atualizarPaineis(feedbackMsg, feedbackErro);
                        }
                    });
                }

                if (btnTest) {
                    btnTest.addEventListener('click', async function () {
                        if (state.busy) return;
                        state.busy = true;
                        definirControlesOcupados('Enviando notificação de teste...');

                        var feedbackMsg = '';
                        var feedbackErro = false;
                        try {
                            var info = await obterSubscricaoAtual(cfg);
                            var endpoint = info.subscription ? (info.subscription.endpoint || '') : '';
                            var resp = await postJson(cfg.testUrl, endpoint ? { endpoint: endpoint } : {}, cfg);
                            var data = {};
                            try {
                                data = await resp.json();
                            } catch (e) {
                                data = {};
                            }
                            if (resp.ok && data.ok) {
                                feedbackMsg = data.mensagem || 'Notificação de teste enviada com sucesso!';
                            } else {
                                feedbackMsg = data.mensagem || 'Não foi possível enviar a notificação de teste.';
                                feedbackErro = true;
                            }
                        } catch (err) {
                            console.error('Erro ao testar push:', err);
                            feedbackMsg = 'Falha de conexão ao enviar notificação de teste.';
                            feedbackErro = true;
                        } finally {
                            state.busy = false;
                            await atualizarPaineis(feedbackMsg, feedbackErro);
                        }
                    });
                }
            });
        }

        function removerBanner() {
            var existing = document.getElementById('push-notification-banner');
            if (existing && existing.parentNode) {
                existing.parentNode.removeChild(existing);
            }
        }

        function exibirBannerOptIn() {
            if (!env.hasSupport || env.iosRequiresStandalone || !cfg.vapidKey) return;
            if (Notification.permission !== 'default') return;
            if (document.querySelector('[data-push-panel]')) return;
            if (document.getElementById('push-notification-banner')) return;

            try {
                if (window.sessionStorage && window.sessionStorage.getItem(BANNER_DISMISS_KEY) === '1') {
                    return;
                }
            } catch (e) {
                // Ignora caso sessionStorage esteja indisponível
            }

            var banner = document.createElement('div');
            banner.id = 'push-notification-banner';
            banner.setAttribute('role', 'region');
            banner.setAttribute('aria-label', 'Ativar notificações push');
            banner.style.position = 'fixed';
            banner.style.bottom = '80px';
            banner.style.left = '50%';
            banner.style.transform = 'translateX(-50%)';
            banner.style.background = '#1e293b';
            banner.style.color = '#f8fafc';
            banner.style.padding = '10px 16px';
            banner.style.borderRadius = '999px';
            banner.style.border = '1px solid rgba(255,255,255,0.14)';
            banner.style.boxShadow = '0 8px 24px rgba(15,23,42,0.35)';
            banner.style.zIndex = '1040';
            banner.style.display = 'flex';
            banner.style.alignItems = 'center';
            banner.style.gap = '10px';
            banner.style.fontSize = '0.84rem';
            banner.style.maxWidth = 'calc(100vw - 24px)';

            var icon = document.createElement('i');
            icon.className = 'bi bi-bell-fill text-warning';
            icon.setAttribute('aria-hidden', 'true');

            var texto = document.createElement('span');
            texto.textContent = 'Ativar alertas no aparelho?';

            var btnAtivar = document.createElement('button');
            btnAtivar.type = 'button';
            btnAtivar.id = 'btn-enable-push';
            btnAtivar.className = 'btn btn-sm btn-primary rounded-pill py-1 px-3';
            btnAtivar.style.fontSize = '0.78rem';
            btnAtivar.textContent = 'Ativar';

            var btnFechar = document.createElement('button');
            btnFechar.type = 'button';
            btnFechar.id = 'btn-close-push';
            btnFechar.className = 'btn btn-sm text-white p-0 border-0';
            btnFechar.setAttribute('aria-label', 'Dispensar aviso de notificações');
            var closeIcon = document.createElement('i');
            closeIcon.className = 'bi bi-x-lg';
            closeIcon.setAttribute('aria-hidden', 'true');
            btnFechar.appendChild(closeIcon);

            btnAtivar.addEventListener('click', async function () {
                btnAtivar.disabled = true;
                try {
                    var res = await subscribeCurrentDevice({ interactive: true });
                    removerBanner();
                    if (!res.ok) {
                        try {
                            window.sessionStorage.setItem(BANNER_DISMISS_KEY, '1');
                        } catch (e) {}
                    }
                } catch (err) {
                    console.error('Erro ao ativar notificações pelo banner:', err);
                    removerBanner();
                } finally {
                    await atualizarPaineis();
                }
            });

            btnFechar.addEventListener('click', function () {
                try {
                    window.sessionStorage.setItem(BANNER_DISMISS_KEY, '1');
                } catch (e) {}
                removerBanner();
            });

            banner.appendChild(icon);
            banner.appendChild(texto);
            banner.appendChild(btnAtivar);
            banner.appendChild(btnFechar);
            document.body.appendChild(banner);
        }

        function desvincularComTimeout() {
            if (navigator.onLine === false) {
                return Promise.resolve();
            }
            var timeoutPromise = new Promise(function (resolve) {
                setTimeout(resolve, LOGOUT_CLEANUP_TIMEOUT_MS);
            });
            return Promise.race([
                unsubscribeCurrentDevice({ manterPreferencia: true }).catch(function () {}),
                timeoutPromise
            ]);
        }

        function vincularInterceptadorLogout() {
            var logoutPath = normalizarPath(cfg.logoutUrl);
            if (!logoutPath) return;

            document.addEventListener('submit', function (event) {
                var form = event.target;
                if (!form || form.tagName !== 'FORM') return;
                if (form.dataset.ksPushLogoutDone === '1') return;

                var actionPath = normalizarPath(form.getAttribute('action') || '');
                if (actionPath !== logoutPath) return;

                event.preventDefault();
                form.dataset.ksPushLogoutDone = '1';

                desvincularComTimeout().finally(function () {
                    HTMLFormElement.prototype.submit.call(form);
                });
            }, true);

            document.addEventListener('click', function (event) {
                if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
                    return;
                }
                var anchor = event.target && event.target.closest ? event.target.closest('a[href]') : null;
                if (!anchor || anchor.dataset.ksPushLogoutDone === '1') return;

                var hrefPath = normalizarPath(anchor.getAttribute('href') || '');
                if (hrefPath !== logoutPath) return;

                event.preventDefault();
                anchor.dataset.ksPushLogoutDone = '1';

                var destino = anchor.href;
                desvincularComTimeout().finally(function () {
                    window.location.assign(destino);
                });
            }, true);
        }

        // Exposição controlada para debug/compatibilidade sem expor segredos
        window.KSPush = {
            subscribe: subscribeCurrentDevice,
            unsubscribe: unsubscribeCurrentDevice,
            refresh: atualizarPaineis
        };

        // Inicialização
        vincularPaineis();
        vincularInterceptadorLogout();

        if (env.hasSupport && !env.iosRequiresStandalone && cfg.vapidKey) {
            // Registra o Service Worker sem pedir permissão automática
            obterRegistration(cfg)
                .then(async function (regRes) {
                    if (regRes && regRes.registration) {
                        // Só sincroniza silenciosamente se o usuário optou por receberPush E já deu permissão
                        if (state.receberPush && Notification.permission === 'granted') {
                            await subscribeCurrentDevice({ interactive: false });
                        } else if (Notification.permission === 'default') {
                            exibirBannerOptIn();
                        }
                    }
                })
                .catch(function (err) {
                    console.error('Erro na inicialização de WebPush:', err);
                })
                .finally(function () {
                    atualizarPaineis();
                });
        } else {
            atualizarPaineis();
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initPushManager);
    } else {
        initPushManager();
    }
})();
