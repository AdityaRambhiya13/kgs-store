import { Link } from 'react-router-dom'

export default function Footer() {
    return (
        <footer className="site-footer">
            <div className="footer-inner">
                <div className="footer-brand">
                    <span className="footer-logo">🌾 Ketan General Stores</span>
                    <p className="footer-tagline">Your trusted neighbourhood grain store since decades.</p>
                </div>

                <div className="footer-cols">
                    <div className="footer-col">
                        <h4>📍 Store Address</h4>
                        <p>G3, G4, Vasant Chamber,<br />
                            Gupte Road,<br />
                            Dombivali (West) — 421202</p>
                    </div>

                    <div className="footer-col">
                        <h4>📞 Contact &amp; Support</h4>
                        <a href="tel:+919987502271">+91 99875 02271</a>
                        <a href="https://wa.me/919987502271" target="_blank" rel="noopener noreferrer">💬 Chat on WhatsApp</a>
                        <p style={{ marginTop: 6 }}>Monday to Sunday: 9 AM – 10 PM</p>
                    </div>

                    <div className="footer-col">
                        <h4>🚚 Delivery &amp; Policies</h4>
                        <p>Delivery: Dombivali</p>
                        <Link to="/privacy">Privacy Policy</Link>
                        <Link to="/terms">Terms &amp; Conditions</Link>
                        <Link to="/refund-policy">Cancellation &amp; Refunds</Link>
                        <Link to="/faq">FAQ &amp; Help</Link>
                    </div>
                </div>

                <div className="footer-bottom">
                    <p>© {new Date().getFullYear()} Ketan General Stores · All rights reserved</p>
                    <p className="footer-note">🔒 Secure · Cash on Delivery · Quality Guaranteed</p>
                </div>
            </div>
        </footer>
    )
}
