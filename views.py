from urllib import request
from django.shortcuts import render, redirect, get_object_or_404
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
import uuid
import json
from .models import Symptom, PredictionSession, SymptomResponse, PredictionResult, DogBreed
from .ml_model import predictor

# NEW: Authentication imports
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.contrib.auth.decorators import login_required
from django.contrib import messages

# NEW: PDF imports
from django.http import HttpResponse
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from io import BytesIO

# ===== AUTHENTICATION VIEWS =====
def register_view(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Registration successful!')
            return redirect('prediction/dashboard')
    else:
        form = UserCreationForm()
    return render(request, 'prediction/register.html', {'form': form})

def login_view(request):
    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            user = authenticate(username=username, password=password)
            if user is not None:
                login(request, user)
                messages.success(request, f'Welcome back, {username}!')
                return redirect('dashboard')
    else:
        form = AuthenticationForm()
    return render(request, 'prediction/login.html', {'form': form})

def logout_view(request):
    logout(request)
    messages.success(request, 'You have been logged out.')
    return redirect('home')


def about(request):
    return render(request, 'prediction/about.html')


def contact(request):
    return render(request, 'prediction/contact.html')

@login_required
def dashboard(request):
    user_sessions = PredictionSession.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'prediction/dashboard.html', {'sessions': user_sessions})

def home(request):
    """Home page - redirects to form or dashboard"""
    if request.user.is_authenticated:
        return redirect('dashboard')
    else:
        return redirect('google_form')

# ===== EXISTING FUNCTIONALITY (UPDATED) =====
@api_view(['GET', 'POST'])
def google_form_start(request):
    """Google Forms-style symptom checker - UPDATED with user tracking"""
    if request.method == 'GET':
        try:
            # Get all options from ML model for the form
            breeds = predictor.get_all_breeds()
            diets = predictor.get_diet_options()
            environments = predictor.get_environment_options()
            weather_options = predictor.get_weather_options()
            kapon_options = predictor.get_kapon_options()
            vaccination_options = predictor.get_vaccination_options()
            symptoms = predictor.get_all_symptoms()
            
            return render(request, 'prediction/google_form.html', {
                'breeds': breeds,
                'diets': diets,
                'environments': environments,
                'weather_options': weather_options,
                'kapon_options': kapon_options,
                'vaccination_options': vaccination_options,
                'symptoms': symptoms,  
            })
        except Exception as e:
            return render(request, 'prediction/error.html', {
                'error': f'Error loading form: {str(e)}'
            })
    
    elif request.method == 'POST':
        try:
            print("=== FORM SUBMISSION STARTED ===")
            
            # Extract form data
            breed = request.POST.get('breed', 'Labrador')
            age = request.POST.get('age', '24')
            weight = request.POST.get('weight', '15')
            diet = request.POST.get('diet', 'Dog Food')
            environment = request.POST.get('environment', 'Indoor')
            weather = request.POST.get('weather', 'Sunny')
            kapon = request.POST.get('kapon', 'No')
            vaccination = request.POST.get('vaccination', '5-in-1')
            temperature = request.POST.get('temperature', '38.5') # Default normal temp
            duration = request.POST.get('duration', '3')
            
            # Get all symptom responses
            symptoms_present = request.POST.getlist('symptoms')
            
            print(f"📋 Form data - Breed: {breed}, Age: {age}, Symptoms: {symptoms_present}")
            
            prediction_data = {
                'breed': breed,
                'age': age, 
                'weight': weight, 
                'temperature': temperature, 
                'duration': duration,       
                'diet': diet,
                'environment': environment,
                'weather': weather,
                'kapon': kapon,
                'vaccination': vaccination,
                'symptoms': symptoms_present  
            }
            
            print(f"Sending to ML model: {prediction_data}")
            
            # Get prediction from ML model
            ml_result = predictor.predict(prediction_data)
            print(f"ML Model returned: {ml_result}")
            
            if ml_result is None:
                raise ValueError("ML model returned None")
            
            # NEW: Save to database with user information
            session_id = f"session_{uuid.uuid4().hex[:8]}"
            
            # Get or create breed
            breed_obj, created = DogBreed.objects.get_or_create(name=breed)
            
            # Create prediction session
            prediction_session = PredictionSession.objects.create(
                user=request.user if request.user.is_authenticated else None,
                session_id=session_id,
                breed=breed_obj,
                age=int(age) if age else None,
                weight=float(weight) if weight else None,
                diet=diet,
                environment=environment,
                weather=weather,
                kapon=kapon,
                vaccination=vaccination
            )
            
            # Save symptom responses
            for symptom_name in symptoms_present:
                symptom_obj, created = Symptom.objects.get_or_create(
                    name=symptom_name,
                    defaults={'category': 'general', 'description': ''}
                )
                SymptomResponse.objects.create(
                    session=prediction_session,
                    symptom=symptom_obj,
                    present=True
                )
            
            # Save prediction result
            prediction_result = PredictionResult.objects.create(
                session=prediction_session,
                primary_disease=ml_result.get('primary_prediction', 'Unknown'),
                confidence=ml_result.get('confidence', 0.0),
                top_predictions=ml_result.get('top_predictions', []),
                symptoms_checked=symptoms_present
            )
            
            # Create prediction result for template
            prediction_result_data = {
                'primary_disease': ml_result.get('primary_prediction', 'Unknown'),
                'confidence': ml_result.get('confidence', 0.0),
                'top_predictions': ml_result.get('top_predictions', []),
                'session_id': session_id
            }
            
            print(" Prediction successful, rendering result...")
            
            return render(request, 'prediction/result.html', {
                'prediction': prediction_result_data,
                'symptoms_checked': symptoms_present,
                'ml_result': ml_result,
                'session_id': session_id
            })
            
        except Exception as e:
            print(f"Error in form submission: {str(e)}")
            import traceback
            print(f"Full traceback: {traceback.format_exc()}")
            
            return render(request, 'prediction/error.html', {
                'error': f'Error processing your request: {str(e)}'
            })

# ===== PDF GENERATION =====
def generate_pdf(request, session_id):
    """Generate PDF report for a prediction session"""
    # Get the prediction session
    session = get_object_or_404(PredictionSession, session_id=session_id)
    
    # Check if user owns this session (if logged in)
    if request.user.is_authenticated and session.user != request.user:
        return HttpResponse("You don't have permission to view this report", status=403)
    
    prediction_result = get_object_or_404(PredictionResult, session=session)
    symptom_responses = SymptomResponse.objects.filter(session=session, present=True)
    
    # Create PDF
    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=letter)
    
    # PDF Header
    p.setFont("Helvetica-Bold", 16)
    p.drawString(100, 750, "Dog Health Assessment Report")
    
    # Dog Information
    p.setFont("Helvetica", 12)
    p.drawString(100, 720, f"Session ID: {session.session_id}")
    if session.breed:
        p.drawString(100, 700, f"Breed: {session.breed.name}")
    if session.age:
        p.drawString(100, 680, f"Age: {session.age} months")
    if session.weight:
        p.drawString(100, 660, f"Weight: {session.weight} kg")
    p.drawString(100, 640, f"Diet: {session.diet}")
    p.drawString(100, 620, f"Environment: {session.environment}")
    p.drawString(100, 600, f"Weather: {session.weather}")
    p.drawString(100, 580, f"Neutered/Spayed: {session.kapon}")
    p.drawString(100, 560, f"Vaccination: {session.vaccination}")
    p.drawString(100, 540, f"Assessment Date: {session.created_at.strftime('%Y-%m-%d %H:%M')}")
    
    # Symptoms Section
    p.setFont("Helvetica-Bold", 14)
    p.drawString(100, 510, "Reported Symptoms:")
    
    p.setFont("Helvetica", 12)
    y_position = 490
    for response in symptom_responses:
        p.drawString(120, y_position, f"• {response.symptom.name}")
        y_position -= 20
        if y_position < 100:
            p.showPage()
            p.setFont("Helvetica", 12)
            y_position = 750
    
    # Diagnosis Section
    p.setFont("Helvetica-Bold", 14)
    p.drawString(100, y_position - 30, "Diagnosis Results:")
    p.setFont("Helvetica", 12)
    p.drawString(120, y_position - 50, f"Primary Disease: {prediction_result.primary_disease}")
    p.drawString(120, y_position - 70, f"Confidence: {prediction_result.confidence * 100:.1f}%")
    
    # Top Predictions
    p.drawString(100, y_position - 100, "Other Possible Conditions:")
    pred_y = y_position - 120
    for pred in prediction_result.top_predictions[:5]:
        if isinstance(pred, dict):
            disease = pred.get('disease', 'Unknown')
            confidence = pred.get('confidence', 0)
            p.drawString(120, pred_y, f"• {disease} ({confidence * 100:.1f}%)")
        else:
            p.drawString(120, pred_y, f"• {pred}")
        pred_y -= 20
        if pred_y < 100:
            p.showPage()
            p.setFont("Helvetica", 12)
            pred_y = 750
    
    p.save()
    
    # Prepare response
    buffer.seek(0)
    response = HttpResponse(buffer, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="dog_health_report_{session_id}.pdf"'
    
    return response

# ===== EXISTING API FUNCTIONS (UNCHANGED) =====
@api_view(['POST'])
def predict_disease(request):
    """API endpoint for direct prediction"""
    try:
        data = request.data
        result = predictor.predict(data)
        
        if result:
            return Response({
                'success': True,
                'prediction': result['primary_prediction'],
                'top_predictions': result['top_predictions'],
                'features_used': len(result['input_features_used'])
            })
        else:
            return Response({
                'success': False,
                'error': 'Prediction failed'
            }, status=status.HTTP_400_BAD_REQUEST)
            
    except Exception as e:
        return Response({
            'success': False,
            'error': str(e)
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
def get_breeds(request):
    breeds = predictor.get_all_breeds()
    return Response({'breeds': breeds, 'count': len(breeds)})

@api_view(['GET'])
def get_diseases(request):
    diseases = list(predictor.label_encoder.classes_)
    return Response({'diseases': diseases, 'count': len(diseases)})

@api_view(['GET'])
def get_all_options(request):
    return Response({
        'breeds': predictor.get_all_breeds(),
        'diets': predictor.get_diet_options(),
        'environments': predictor.get_environment_options(),
        'weather_options': predictor.get_weather_options(),
        'kapon_options': predictor.get_kapon_options(),
        'vaccination_options': predictor.get_vaccination_options(),
        'symptoms': predictor.get_all_symptoms(),
        'diseases': list(predictor.label_encoder.classes_)
    })