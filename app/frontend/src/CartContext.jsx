import { createContext, useContext, useState, useEffect } from 'react'

const CartContext = createContext(null)

const STORAGE_KEY = 'qs_cart'

function loadCart() {
    try {
        const raw = localStorage.getItem(STORAGE_KEY)
        return raw ? JSON.parse(raw) : {}
    } catch {
        return {}
    }
}

export function CartProvider({ children }) {
    const [cart, setCart] = useState(loadCart)
    const [cartOpen, setCartOpen] = useState(false)
    const [lastAddedAt, setLastAddedAt] = useState(0)

    // Persist to localStorage any time cart changes
    useEffect(() => {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(cart))
    }, [cart])

    // Allow guest carts in localStorage — login is only required at checkout (/confirm)

    const addToCart = (product, delta = 1) => {
        if (!product || product.id == null) return
        if (delta > 0 && product.in_stock === false) {
            return
        }
        const safePrice = Number(product.price ?? product.variants?.[0]?.price ?? 0)
        const safeMrp = Number(product.mrp ?? safePrice)
        setCart(prev => {
            const current = prev[product.id]?.quantity || 0
            const next = Math.max(0, Math.min(100, current + delta))
            if (next === 0) {
                const { [product.id]: _, ...rest } = prev
                return rest
            }
            return {
                ...prev,
                [product.id]: {
                    id: product.id,
                    name: product.name || product.base_name || 'Item',
                    price: Number.isFinite(safePrice) ? safePrice : 0,
                    mrp: Number.isFinite(safeMrp) ? safeMrp : (Number.isFinite(safePrice) ? safePrice : 0),
                    unit: product.unit || 'pc',
                    in_stock: product.in_stock !== false,
                    image_url: product.image_url || '',
                    quantity: next,
                },
            }
        })
        // Fire bounce animation on add
        if (delta > 0) {
            const ts = Date.now()
            setLastAddedAt(ts)
            // Dispatch custom event
            window.dispatchEvent(new CustomEvent('kgs-cart-add', { detail: { ts } }))
        }
    }


    const setQuantity = (productId, qty) => {
        const safeQty = Math.min(100, Math.max(0, Number(qty) || 0))
        if (safeQty <= 0) {
            setCart(prev => {
                const { [productId]: _, ...rest } = prev
                return rest
            })
        } else {
            setCart(prev => {
                const existing = prev[productId]
                if (!existing) return prev
                if (safeQty > existing.quantity && existing.in_stock === false) return prev
                return { ...prev, [productId]: { ...existing, quantity: safeQty } }
            })
        }
    }

    const removeFromCart = (productId) => {
        setCart(prev => {
            const { [productId]: _, ...rest } = prev
            return rest
        })
    }

    const clearCart = () => setCart({})

    const cartItems = Object.values(cart)
    const cartCount = cartItems.reduce((sum, i) => sum + i.quantity, 0)
    const cartTotal = cartItems.reduce((sum, i) => sum + i.price * i.quantity, 0)

    return (
        <CartContext.Provider value={{
            cart, cartItems, cartCount, cartTotal,
            addToCart, setQuantity, removeFromCart, clearCart,
            cartOpen, setCartOpen,
            lastAddedAt,
        }}>
            {children}
        </CartContext.Provider>
    )
}

// eslint-disable-next-line react-refresh/only-export-components
export const useCart = () => {
    const ctx = useContext(CartContext)
    if (!ctx) throw new Error('useCart must be used within CartProvider')
    return ctx
}
