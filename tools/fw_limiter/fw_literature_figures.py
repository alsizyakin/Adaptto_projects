"""Original explanatory figures for docs/fw_control_literature.md.

These are analytical illustrations, not Simulink results or controller tests.
Run from any directory; output paths are resolved relative to this repository.
"""
from pathlib import Path
import json
import os
ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault('MPLCONFIGDIR', str(ROOT / 'tmp/fw_literature_full_20261113/mplconfig'))
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from scipy import signal

OUT = ROOT / 'docs/img/fw_control_literature'
OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.grid': True, 'grid.alpha': .2, 'savefig.dpi': 160})
R, LD, LQ, PSI, P, IMAX = .02, .00031, .000305, .1024, 11, 420.
UFW, UMAX = .95 * 440 / np.sqrt(3), .99 * 440 / np.sqrt(3)

def save(fig, name):
    fig.savefig(OUT / (name + '.png'), bbox_inches='tight')
    fig.savefig(OUT / (name + '.svg'), bbox_inches='tight')
    plt.close(fig)

def voltage(d, q, wm):
    we = P * wm
    vd, vq = R*d-we*LQ*q, R*q+we*(PSI+LD*d)
    return vd, vq, np.hypot(vd, vq)

def constraints():
    d, q = np.meshgrid(np.linspace(-450,450,701), np.linspace(-450,450,701))
    th = np.linspace(0,2*np.pi,801)
    fig, axes = plt.subplots(1,3,figsize=(14,5),sharex=True,sharey=True)
    for ax, wm in zip(axes,[150,300,450]):
        _,_,u = voltage(d,q,wm)
        feasible = (d*d+q*q<=IMAX**2) & (u<=UFW)
        ax.contourf(d,q,feasible.astype(float),levels=[.5,1.5],colors=['#d3ecd9'])
        ax.contour(d,q,u,levels=[UFW],colors=['#d06b21'],linewidths=2)
        ax.plot(IMAX*np.cos(th),IMAX*np.sin(th),color='#305b93',lw=2,label='Токовый круг')
        ax.axvline(0,color='gray',lw=.6);ax.axhline(0,color='gray',lw=.6)
        ax.set(title=f'ωm = {wm} рад/с',xlabel='Id, А',xlim=(-450,450),ylim=(-450,450))
        ax.set_aspect('equal')
    axes[0].set_ylabel('Iq, А')
    fig.suptitle('Стационарная допустимая область: ток 420 А и напряжение Ufw = 241,33 В\n'
                 'Синяя граница — ток; оранжевая — напряжение. Зелёная область — их пересечение; Rs учтено.',fontsize=13)
    fig.tight_layout(rect=[0,0,1,.88]);save(fig,'01_constraints')

def sensitivity():
    d=np.linspace(-420,0,1800)
    fig,axes=plt.subplots(2,1,figsize=(10,7),sharex=True)
    for q in [150,233,240]:
        vd,vq,u=voltage(d,q,300)
        g=(R*vd+P*300*LD*vq)/u
        axes[0].plot(d,u,label=f'Iq = {q} А')
        axes[1].plot(d,g)
    axes[0].axhline(UFW,color='black',ls='--',label='Ufw')
    axes[0].axhline(UMAX,color='gray',ls=':',label='Umax')
    axes[1].axhline(0,color='black',lw=1)
    axes[0].set(ylabel='Модуль U, В',title='Модуль напряжения имеет минимум даже при постоянных Ld и Lq')
    axes[1].set(xlabel='Id, А',ylabel='∂U/∂Id, В/А',title='Наклон при фиксированном Iq; не модель режима с потерей токового слежения')
    axes[0].legend(ncol=3);fig.tight_layout();save(fig,'02_sensitivity')

def allocation():
    fig,ax=plt.subplots(figsize=(9,6))
    th=np.linspace(0,np.pi/2,300);ax.plot(np.cos(th),np.sin(th),color='black',label='Граница Umax')
    request=np.array([1.2,.7]);radial=request/np.linalg.norm(request)
    variants=[('Запрос',request,'#555555'),('Приоритет d',[1.,0.],'#ca4b3b'),
              ('Радиальная проекция',radial,'#2378ad'),('Ограничение |Ud| ≤ 0,8 Umax',[.8,.6],'#38925b')]
    for name,v,c in variants:
        ax.annotate('',xy=v,xytext=(0,0),arrowprops=dict(arrowstyle='->',color=c,lw=2))
        ax.scatter(*v,color=c,s=35,label=name)
    ax.axvline(.98,color='#ad7928',ls=':');ax.axhline(np.sqrt(1-.98**2),color='#ad7928',ls=':')
    ax.text(.05,.23,'При |Ud| = 0,98 Umax остаётся\n|Uq| ≤ 0,199 Umax',color='#87561a')
    ax.set(xlim=(0,1.35),ylim=(-.03,1.1),xlabel='Ud / Umax',ylabel='Uq / Umax',
           title='Ограничители дают разные направления приложенного напряжения\nГеометрическая иллюстрация, не рекомендация одного варианта')
    ax.set_aspect('equal');ax.legend(loc='upper right',fontsize=9);fig.tight_layout();save(fig,'03_allocation')

def clipping():
    v=np.linspace(0,2,600);ratio=UMAX/UFW
    fig,axes=plt.subplots(1,2,figsize=(12,4.7))
    axes[0].plot(v,1-v,label='По модулю запроса до лимита')
    axes[0].plot(v,1-np.minimum(v,ratio),label='По ограниченному модулю',lw=2.5)
    axes[0].axhline(1-ratio,color='gray',ls=':')
    axes[0].set(xlabel='Uзапрос / Ufw',ylabel='Относительная ошибка',title='Насыщение сжимает информацию об ошибке')
    axes[0].legend(fontsize=9)
    m=np.linspace(.85,.99,500);rate=2.5/LD*(.99/m-1)
    axes[1].plot(m,rate,color='#2378ad')
    axes[1].scatter([.95],[2.5/LD*(.99/.95-1)],color='#c44d3a')
    axes[1].annotate('mFW = 0,95: 339,56 А/с',xy=(.95,339.56),xytext=(.87,680),
                     arrowprops=dict(arrowstyle='->'),fontsize=10)
    axes[1].set(xlabel='mFW при mPWM = 0,99',ylabel='Макс. скорость усиления ОП, А/с',title='Интегральная часть F06, Kψ = 2,5 Вб/с')
    fig.suptitle('Постоянные Vdc, FF и пределы; фильтр установился. Ограничение ошибки ±1 не показано.',fontsize=11)
    fig.tight_layout(rect=[0,0,1,.93]);save(fig,'04_clipping')

def dynamics():
    ti,tf=.001,.008
    fig,axes=plt.subplots(1,2,figsize=(12,4.8))
    t=np.linspace(0,.25,3000)
    for a in [30.,120.,600.]:
        sys=signal.TransferFunction([a],[ti*tf,ti+tf,1,a])
        tt,y=signal.step(sys,T=t)
        axes[0].plot(tt*1000,y,label=f'K·G₀ = {a:g} с⁻¹')
    axes[0].axhline(1,color='gray',ls=':');axes[0].legend(fontsize=9)
    axes[0].set(xlabel='Время, мс',ylabel='Нормированный отклик',title='И-интегратор + две инерционности\nτi = 1 мс, τf = 8 мс')
    g=np.linspace(.01,2.05,500)
    without=np.abs(1-g)
    delayed=np.array([np.max(np.abs(np.roots([1,-1,x]))) for x in g])
    axes[1].plot(g,without,label='Без дополнительной задержки')
    axes[1].plot(g,delayed,label='С задержкой ещё на один такт')
    axes[1].axhline(1,color='black',ls='--',label='Граница устойчивости')
    axes[1].set(xlabel='Ts · K · G₀',ylabel='Максимальный модуль корня',title='Статический объект, дискретный интегратор\nДругие инерционности в правом примере исключены')
    axes[1].legend(fontsize=9)
    fig.suptitle('Учебные модели: показывают механизм, не являются расчётом устойчивости F06/F07',fontsize=12)
    fig.tight_layout(rect=[0,0,1,.91]);save(fig,'05_dynamics')

def architecture():
    fig,ax=plt.subplots(figsize=(13,5.4));ax.set(xlim=(0,13),ylim=(0,5.4));ax.axis('off')
    def box(x,y,w,h,txt,color='#e6eef5'):
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.07',fc=color,ec='#4b6476'))
        ax.text(x+w/2,y+h/2,txt,ha='center',va='center',fontsize=10)
    def arrow(a,b,txt=None):
        ax.annotate('',xy=b,xytext=a,arrowprops=dict(arrowstyle='->',lw=1.5,color='#405260'))
        if txt:ax.text((a[0]+b[0])/2,(a[1]+b[1])/2+.14,txt,ha='center',fontsize=9)
    box(.1,2.5,1.6,1,'Запрос\nмомента / q')
    box(2.3,2.5,1.9,1,'Формирование\nIdreq / Iqreq\nи токовый круг')
    box(5,2.5,1.8,1,'ПИ токов\n+ компенсация')
    box(7.5,2.5,1.9,1,'Распределение\nи ограничение U')
    box(10.1,2.5,2.3,1,'ШИМ, инвертор\nи машина')
    for a,b in [((1.7,3),(2.3,3)),((4.2,3),(5,3)),((6.8,3),(7.5,3)),((9.4,3),(10.1,3))]:arrow(a,b)
    box(2.3,.2,1.9,1.1,'FF + коррекция\nпо обратной связи\n+ предел состояния','#f7ead9')
    box(6,.2,3.2,1.1,'Выбор ошибки FW\nU / Uq / остаток насыщения\nФильтр и нормировка','#f7ead9')
    arrow((6,.75),(4.2,.75));arrow((3.25,1.3),(3.25,2.5))
    arrow((7.13,3),(7.13,1.3));arrow((9.7,3),(8.65,1.3))
    ax.text(7.1,3.7,'Запрос U',ha='center',fontsize=10)
    ax.text(9.7,3.7,'Ограниченный U',ha='center',fontsize=10)
    arrow((11.3,2.5),(11.3,1.65));arrow((11.3,1.65),(5.9,1.65));arrow((5.9,1.65),(5.9,2.5))
    ax.text(10.2,1.8,'Измеренные Id / Iq',ha='center',fontsize=10)
    arrow((8.4,3.5),(8.4,4.35));arrow((8.4,4.35),(5.9,4.35));arrow((5.9,4.35),(5.9,3.5))
    ax.text(7.1,4.55,'Anti-windup по фактическому ограничению',ha='center',fontsize=11)
    ax.set_title('Три разных задачи: допустимое задание, токовое слежение, ослабление поля',fontsize=13)
    fig.tight_layout();save(fig,'06_architecture')

def verify():
    d=np.linspace(-400,-10,200);q=150.;h=1e-3
    vd,vq,u=voltage(d,q,300)
    analytic=(R*vd+P*300*LD*vq)/u
    numeric=(voltage(d+h,q,300)[2]-voltage(d-h,q,300)[2])/(2*h)
    err=float(np.max(np.abs(analytic-numeric)));assert err<1e-7
    we=3300.;q=233.
    # Solve U(Id)^2 = Ufw^2 with Rs retained.
    a=R*R+(we*LD)**2
    b=2*(-R*we*LQ*q+we*LD*(R*q+we*PSI))
    c=(we*LQ*q)**2+(R*q+we*PSI)**2-UFW**2
    roots=np.sort(np.roots([a,b,c]))
    assert len(roots)==2 and np.isreal(roots).all()
    assert np.all(np.hypot(roots,q)<IMAX)
    ti,tf=.001,.008;boundary=1/ti+1/tf
    assert np.max(np.real(np.roots([ti*tf,ti+tf,1,.99*boundary])))<0
    assert np.max(np.real(np.roots([ti*tf,ti+tf,1,1.01*boundary])))>0
    assert np.max(np.abs(np.roots([1,-1,.99])))<1
    assert np.max(np.abs(np.roots([1,-1,1.01])))>1
    result={'purpose':'Analytical illustrations only; no Simulink runs',
            'parameters':{'Rs':R,'Ld':LD,'Lq':LQ,'psi':PSI,'p':P,'Imax':IMAX},
            'Ufw_V':UFW,'Umax_V':UMAX,'derivative_max_error_V_per_A':err,
            'two_roots_Id_A':roots.tolist(),'two_roots_current_A':np.hypot(roots,q).tolist(),
            'limited_normalized_error':1-UMAX/UFW,
            'extra_weakening_rate_A_per_s':2.5/LD*(UMAX/UFW-1),
            'minimum_time_extra_100A_s':100/(2.5/LD*(UMAX/UFW-1)),
            'toy_routh_boundary_per_s':boundary,'assertions_passed':True}
    (ROOT/'docs/data/fw_literature_analytical_checks.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    verify()
    for fn in [constraints,sensitivity,allocation,clipping,dynamics,architecture]:fn()
