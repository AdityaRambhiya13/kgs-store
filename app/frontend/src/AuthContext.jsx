import React, { createContext, useContext, useState, useEffect } from 'react';
import { login, getProfile } from './api';

const AuthContext = createContext();

// eslint-disable-next-line react-refresh/only-export-components
export const useAuth = () => useContext(AuthContext);

export const AuthProvider = ({ children }) => {
    const [user, setUser] = useState(() => {
        const phone = localStorage.getItem('kgsPhone') || '';
        const token = localStorage.getItem('kgsToken');
        const name = localStorage.getItem('kgsName');
        let address = localStorage.getItem('kgsAddress');
        if (address) {
            try { address = JSON.parse(address); } catch { address = null; }
        }
        return token ? { phone, token, name, address } : null;
    });
    const loading = false;

    const clearSession = (redirectToLogin = false) => {
        localStorage.removeItem('kgsPhone');
        localStorage.removeItem('kgsToken');
        localStorage.removeItem('kgsName');
        localStorage.removeItem('kgsAddress');
        localStorage.removeItem('qs_cart');
        sessionStorage.removeItem('pendingUpiToken');
        sessionStorage.removeItem('pendingUpiTotal');
        setUser(null);
        if (redirectToLogin) {
            window.location.href = '/login';
        }
    };

    const logout = () => clearSession(true);

    const updateName = (name) => {
        localStorage.setItem('kgsName', name);
        setUser(prev => prev ? { ...prev, name } : prev);
    };

    const updateAddress = (address) => {
        const addressStr = typeof address === 'object' ? JSON.stringify(address) : address;
        localStorage.setItem('kgsAddress', addressStr);
        let parsedAddr = address;
        if (typeof address === 'string') {
            try { parsedAddr = JSON.parse(address) } catch { parsedAddr = address }
        }
        setUser(prev => prev ? { ...prev, address: parsedAddr } : prev);
    };

    useEffect(() => {
        const token = localStorage.getItem('kgsToken');

        if (token) {
            // Always refresh profile from server to ensure data is fresh
            getProfile()
            .then(data => {
                if (data) {
                    if (data.name) localStorage.setItem('kgsName', data.name);
                    if (data.address) {
                        const addrStr = typeof data.address === 'object' ? JSON.stringify(data.address) : data.address;
                        localStorage.setItem('kgsAddress', addrStr);
                        let parsed = data.address;
                        if (typeof data.address === 'string') {
                            try { parsed = JSON.parse(data.address); } catch { parsed = data.address; }
                        }
                        setUser(prev => prev ? ({
                            ...prev,
                            phone: data.phone || prev.phone,
                            name: data.name || prev.name,
                            email: data.email || prev.email,
                            email_verified: Boolean(data.email_verified),
                            phone_verified: Boolean(data.phone_verified),
                            whatsapp_opt_in: data.whatsapp_opt_in !== false,
                            address: parsed,
                        }) : prev);
                        return;
                    }
                    setUser(prev => prev ? ({
                        ...prev,
                        phone: data.phone || prev.phone,
                        name: data.name || prev.name,
                        email: data.email || prev.email,
                        email_verified: Boolean(data.email_verified),
                        phone_verified: Boolean(data.phone_verified),
                        whatsapp_opt_in: data.whatsapp_opt_in !== false,
                    }) : prev);
                }
            })
            .catch(() => {}) // Silently ignore network errors
        }

        const onAuthError = () => {
            const pubPaths = ['/', '/login', '/signup', '/forgot-pin', '/reset-pin', '/privacy', '/terms', '/refund-policy', '/faq'];
            const onPublicPage = pubPaths.includes(window.location.pathname);
            clearSession(!onPublicPage);
        };
        window.addEventListener('auth-error', onAuthError);
        return () => window.removeEventListener('auth-error', onAuthError);
    }, []);

    const completeAuth = (res) => {
        if (res.phone != null) localStorage.setItem('kgsPhone', res.phone);
        localStorage.setItem('kgsToken', res.access_token);
        if (res.name) localStorage.setItem('kgsName', res.name);

        let parsedAddr = null;
        if (res.address) {
            const addrStr = typeof res.address === 'object' ? JSON.stringify(res.address) : res.address;
            localStorage.setItem('kgsAddress', addrStr);
            if (typeof res.address === 'object') {
                parsedAddr = res.address;
            } else {
                try { parsedAddr = JSON.parse(res.address); } catch { parsedAddr = res.address; }
            }
        }

        setUser({
            phone: res.phone || '',
            token: res.access_token,
            name: res.name,
            email: res.email || null,
            email_verified: Boolean(res.email_verified),
            phone_verified: Boolean(res.phone_verified),
            whatsapp_opt_in: res.whatsapp_opt_in !== false,
            address: parsedAddr,
        });
    };

    const markPhoneVerified = (verifiedPhone) => {
        if (verifiedPhone) localStorage.setItem('kgsPhone', verifiedPhone);
        setUser(prev => prev ? {
            ...prev,
            phone: verifiedPhone || prev.phone,
            phone_verified: true,
        } : prev);
    };

    const loginFunc = async (identifier, pin) => {
        const res = await login(identifier, pin);
        completeAuth(res);
        return true;
    };

    return (
        <AuthContext.Provider value={{ user, loading, login: loginFunc, logout, updateName, updateAddress, completeAuth, markPhoneVerified }}>
            {!loading && children}
        </AuthContext.Provider>
    );
};
