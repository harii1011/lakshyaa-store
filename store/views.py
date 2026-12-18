from decimal import Decimal
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.db import transaction
from .models import Category, Product, Order, OrderItem


def _get_cart_details(request):
    """Helper to calculate cart items, subtotal, 5% GST, and grand total from session."""
    cart = request.session.get('cart', {})
    cart_items = []
    subtotal = Decimal('0.00')
    total_qty = 0

    for product_id, quantity in cart.items():
        product = Product.objects.filter(id=product_id).first()
        if product:
            line_total = product.price * quantity
            subtotal += line_total
            total_qty += quantity
            cart_items.append({
                'product': product,
                'quantity': quantity,
                'line_total': line_total,
            })

    gst_amount = (subtotal * Decimal('0.05')).quantize(Decimal('0.01'))
    grand_total = subtotal + gst_amount
    return {
        'cart_items': cart_items,
        'subtotal': subtotal,
        'gst_amount': gst_amount,
        'grand_total': grand_total,
        'total_qty': total_qty,
    }


def product_list(request, category_slug=None):
    categories = Category.objects.all()
    selected_category = None
    products = Product.objects.all().order_by('-created_at')

    if category_slug:
        selected_category = get_object_or_404(Category, slug=category_slug)
        products = products.filter(category=selected_category)

    cart_data = _get_cart_details(request)
    return render(request, 'store/product_list.html', {
        'categories': categories,
        'selected_category': selected_category,
        'products': products,
        'cart_count': cart_data['total_qty'],
    })


def add_to_cart(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    cart = request.session.get('cart', {})
    pid = str(product.id)
    current_qty = cart.get(pid, 0)

    if current_qty + 1 > product.stock:
        messages.warning(request, f"Only {product.stock} unit(s) of '{product.name}' available in stock.")
    else:
        cart[pid] = current_qty + 1
        request.session['cart'] = cart
        messages.success(request, f"Added '{product.name}' to your cart.")

    return redirect(request.META.get('HTTP_REFERER', 'store:product_list'))


def update_cart(request, product_id, action):
    product = get_object_or_404(Product, id=product_id)
    cart = request.session.get('cart', {})
    pid = str(product.id)

    if pid in cart:
        if action == 'increase':
            if cart[pid] + 1 <= product.stock:
                cart[pid] += 1
            else:
                messages.warning(request, f"Maximum available stock ({product.stock}) reached.")
        elif action == 'decrease':
            cart[pid] -= 1
            if cart[pid] <= 0:
                del cart[pid]
        elif action == 'remove':
            del cart[pid]

        request.session['cart'] = cart

    return redirect('store:cart_detail')


def cart_detail(request):
    cart_data = _get_cart_details(request)
    return render(request, 'store/cart.html', {
        **cart_data,
        'cart_count': cart_data['total_qty'],
    })


@transaction.atomic
def checkout(request):
    cart_data = _get_cart_details(request)
    if not cart_data['cart_items']:
        messages.warning(request, "Your cart is empty.")
        return redirect('store:product_list')

    if request.method == 'POST':
        customer_name = request.POST.get('customer_name', '').strip()
        phone = request.POST.get('phone', '').strip()
        address = request.POST.get('address', '').strip()

        if not customer_name or not phone or not address:
            messages.error(request, "Please fill in all customer details.")
            return redirect('store:checkout')

        # Verify stock before saving order
        for item in cart_data['cart_items']:
            if item['quantity'] > item['product'].stock:
                messages.error(request, f"Insufficient stock for {item['product'].name}.")
                return redirect('store:cart_detail')

        order = Order.objects.create(
            customer_name=customer_name,
            phone=phone,
            address=address,
            subtotal=cart_data['subtotal'],
            gst_amount=cart_data['gst_amount'],
            grand_total=cart_data['grand_total'],
        )

        for item in cart_data['cart_items']:
            product = item['product']
            OrderItem.objects.create(
                order=order,
                product=product,
                price=product.price,
                quantity=item['quantity'],
            )
            product.stock -= item['quantity']
            product.save()

        # Clear session cart
        request.session['cart'] = {}
        return render(request, 'store/order_success.html', {'order': order, 'cart_count': 0})

    return render(request, 'store/checkout.html', {
        **cart_data,
        'cart_count': cart_data['total_qty'],
    })
