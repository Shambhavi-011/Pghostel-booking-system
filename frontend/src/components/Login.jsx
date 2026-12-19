import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api, { errorMessage } from '../api';

// Where each role lands after login. The role comes from the server, never from the UI.
const HOME_BY_ROLE = { ADMIN: '/admin', OWNER: '/owner', TENANT: '/my-bookings' };

const inputStyle = { padding: '12px', borderRadius: '8px', border: '1px solid #d5c8de', outline: 'none' };

const Login = () => {
  const [isLogin, setIsLogin] = useState(true);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const navigate = useNavigate();

  const switchMode = () => {
    setIsLogin(!isLogin);
    setError('');
    setNotice('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    setError('');
    setNotice('');

    try {
      if (isLogin) {
        const { data: user } = await api.post('/api/users/login', { email, password });
        const role = String(user.role || 'TENANT').toUpperCase();
        // Interim session until Phase 1 (JWT). The server still decides the role.
        localStorage.setItem('userId', user.id);
        localStorage.setItem('tenantId', user.id); // links new bookings to this account
        localStorage.setItem('userName', user.name);
        localStorage.setItem('userEmail', user.email);
        localStorage.setItem('userRole', role.toLowerCase());
        navigate(HOME_BY_ROLE[role] || '/');
      } else {
        await api.post('/api/users/signup', { name, email, password });
        setIsLogin(true);
        setPassword('');
        setNotice('Account created. Please log in.');
      }
    } catch (requestError) {
      setError(requestError.response
        ? errorMessage(requestError)
        : 'Cannot reach the server. Check that the backend is running.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div style={{ maxWidth: '420px', margin: '60px auto', padding: '30px', background: 'rgba(255, 255, 255, 0.9)', backdropFilter: 'blur(10px)', border: '1px solid #e6d9ef', borderRadius: '15px', boxShadow: '0 10px 25px rgba(128, 96, 143, 0.1)' }}>
      <h2 style={{ textAlign: 'center', marginBottom: '8px', color: '#786d84' }}>
        {isLogin ? 'Welcome to AlgoRooms' : 'Create a student account'}
      </h2>
      <p style={{ textAlign: 'center', margin: '0 0 22px', color: '#999', fontSize: '0.85rem' }}>
        {isLogin
          ? 'Students, PG owners and admins all log in here.'
          : 'PG owner accounts are set up by an administrator.'}
      </p>

      <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '15px' }}>
        {!isLogin && (
          <input type="text" placeholder="Full Name" required autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} style={inputStyle} />
        )}
        <input type="email" placeholder="Email Address" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} style={inputStyle} />
        <input type="password" placeholder="Password" required minLength={isLogin ? undefined : 6} autoComplete={isLogin ? 'current-password' : 'new-password'} value={password} onChange={(e) => setPassword(e.target.value)} style={inputStyle} />

        <button type="submit" disabled={submitting} style={{ padding: '12px', backgroundColor: '#80608f', color: 'white', border: 'none', borderRadius: '8px', cursor: submitting ? 'wait' : 'pointer', fontSize: '16px', fontWeight: 'bold', marginTop: '10px', opacity: submitting ? 0.7 : 1 }}>
          {submitting ? 'Please wait…' : isLogin ? 'Login' : 'Register'}
        </button>

        {error && <p role="alert" style={{ margin: 0, color: '#c0392b', textAlign: 'center' }}>{error}</p>}
        {notice && <p role="status" style={{ margin: 0, color: '#287a36', textAlign: 'center' }}>{notice}</p>}
      </form>

      <p style={{ textAlign: 'center', marginTop: '20px', color: '#786d84', fontSize: '14px' }}>
        {isLogin ? "Don't have an account? " : 'Already have an account? '}
        <button type="button" onClick={switchMode} style={{ background: 'none', border: 'none', padding: 0, color: '#af87c8', fontWeight: 'bold', cursor: 'pointer', textDecoration: 'underline', fontSize: '14px' }}>
          {isLogin ? 'Register here' : 'Login here'}
        </button>
      </p>
    </div>
  );
};

export default Login;
